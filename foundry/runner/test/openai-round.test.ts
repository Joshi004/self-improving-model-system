import assert from 'node:assert/strict'
import { test } from 'node:test'
import { Harness } from '../../../vendor/qvac-harness/index.ts'
import type { ModelRoundIo, ModelRoundRequest, ToolDefinition } from '../../../vendor/qvac-harness/index.ts'
import { frozenClock } from '../clock.ts'
import type { RemoteModel } from '../models.ts'
import { bitdeerEndpoint, proxyEndpoint } from '../bitdeer.ts'
import { openaiRound, type ModelLine } from '../openai-round.ts'
import { answer, startFakeOpenai, type Answer } from './fake-openai.ts'

const KEY = 'test-key-never-logged'
const model: RemoteModel = {
  name: 'test',
  remoteId: 'vendor/test-model',
  student: 'Qwen3.5-2B-Q4_K_M',
  ctxSize: 8_192,
  noThinking: null,
  thinkingRoom: 1_000,
  budget: { requests: 10, tokens: 100_000 }
}

async function withFake(
  script: readonly Answer[],
  run: (ctx: { round: ReturnType<typeof openaiRound>; lines: ModelLine[]; requests: Awaited<ReturnType<typeof startFakeOpenai>>['requests'] }) => Promise<void>,
  overrides: Partial<RemoteModel> = {},
  timeoutMs = 5_000
): Promise<void> {
  const fake = await startFakeOpenai(script)
  const lines: ModelLine[] = []
  try {
    const round = openaiRound(
      { ...model, ...overrides },
      { endpoint: { baseUrl: fake.url, apiKey: KEY }, log: { attempt: 'a1', write: (line) => lines.push(line) }, backoffMs: 1, timeoutMs }
    )
    await run({ round, lines, requests: fake.requests })
  } finally {
    await fake.close()
  }
}

function request(overrides: Partial<ModelRoundRequest> = {}): ModelRoundRequest {
  return {
    runId: 'r1',
    round: 0,
    kind: 'streaming',
    attempt: 0,
    modelId: model.student,
    history: [],
    toolHistory: [
      { role: 'system', content: 'sys' },
      { role: 'user', content: 'Mark task 5 done.' },
      { role: 'assistant', content: '', toolCalls: [{ id: 'call_1', name: 'todo__complete_task', arguments: { task_id: 5 } }] },
      { role: 'tool', content: '[Tool: todo__complete_task (call_1)]\nok', toolCallId: 'call_1' },
      { role: 'tool', content: 'loaded schema' }
    ],
    tools: [
      { type: 'function', name: 'todo__complete_task', description: 'Complete a task.', parameters: { type: 'object', properties: { task_id: { type: 'integer' } }, required: ['task_id'] } }
    ],
    generationParams: { temp: 0.6, top_p: 0.95, top_k: 20, repeat_penalty: 1, reasoning_budget: 0, predict: 500, tool_choice: 'required', parallel_tool_calls: true },
    promptPrefix: '',
    continuationNudge: 'continue',
    deliveredNudge: 'delivered',
    ...overrides
  }
}

function io(events: { type: string; text: string }[] = [], resets = { count: 0 }): ModelRoundIo {
  const push = (event: { type: string; text: string }) => void events.push(event)
  return {
    signal: new AbortController().signal as unknown as ModelRoundIo['signal'],
    emit: push,
    retake: () => {
      resets.count++
      return push
    }
  }
}

test('a round is sent in OpenAI form: structured history, tools, the sampler in OpenAI names', async () => {
  await withFake([answer({ content: ['done'] })], async ({ round, requests }) => {
    await round.port(request(), io())
    const { body, authorization } = requests[0]
    assert.equal(authorization, `Bearer ${KEY}`)
    assert.equal(body.model, 'vendor/test-model')
    assert.equal(body.stream, true)
    assert.deepEqual(body.messages, [
      { role: 'system', content: 'sys' },
      { role: 'user', content: 'Mark task 5 done.' },
      { role: 'assistant', content: null, tool_calls: [{ id: 'call_1', type: 'function', function: { name: 'todo__complete_task', arguments: '{"task_id":5}' } }] },
      { role: 'tool', tool_call_id: 'call_1', content: '[Tool: todo__complete_task (call_1)]\nok' },
      // a tool turn with no call to answer goes as a user turn
      { role: 'user', content: 'loaded schema' }
    ])
    assert.deepEqual(body.tools, [
      { type: 'function', function: { name: 'todo__complete_task', description: 'Complete a task.', parameters: { type: 'object', properties: { task_id: { type: 'integer' } }, required: ['task_id'] } } }
    ])
    // no thinking switch for this model: the cap leaves it room, and nothing else is added
    assert.equal(body.temperature, 0.6)
    assert.equal(body.top_p, 0.95)
    assert.equal(body.max_tokens, 1_500)
    assert.equal(body.tool_choice, 'required')
    assert.equal(body.parallel_tool_calls, true)
    assert.equal('top_k' in body || 'repeat_penalty' in body || 'reasoning_budget' in body, false)
  })
})

test('a model with a thinking switch gets it when the harness asks for no thinking, and no extra room', async () => {
  await withFake([answer({ content: ['x'] })], async ({ round, requests }) => {
    await round.port(request(), io())
    assert.deepEqual(requests[0].body.chat_template_kwargs, { enable_thinking: false })
    assert.equal(requests[0].body.max_tokens, 500)
  }, { noThinking: { chat_template_kwargs: { enable_thinking: false } } })
})

test('deferred tools are sent as the harness renders them: tool_search, then only loaded tools', async () => {
  await withFake([answer({ content: ['x'] })], async ({ round, requests }) => {
    const tools = request().tools!.map((tool) => ({ ...tool, deferLoading: true, group: 'todo' }))
    await round.port(request({ tools, toolHistory: [{ role: 'user', content: 'hi' }] }), io())
    const names = (requests[0].body.tools as { function: { name: string } }[]).map((tool) => tool.function.name)
    assert.deepEqual(names, ['tool_search'])
  })
})

test('the streamed answer is emitted and assembled: thinking, content, tool calls from fragments, stats', async () => {
  const events: { type: string; text: string }[] = []
  await withFake(
    [answer({ thinking: 'hmm', content: ['Do', 'ne'], calls: [{ id: 'c9', name: 'todo__complete_task', args: ['{"task_', 'id": 5}'] }] })],
    async ({ round, lines }) => {
      const result = await round.port(request(), io(events))
      assert.deepEqual(events, [
        { type: 'thinking', text: 'hmm' },
        { type: 'content', text: 'Do' },
        { type: 'content', text: 'ne' }
      ])
      assert.equal(result.contentText, 'Done')
      assert.equal(result.ctxSize, 8_192)
      assert.deepEqual(result.final.toolCalls, [{ id: 'c9', name: 'todo__complete_task', arguments: { task_id: 5 } }])
      assert.equal(result.final.thinkingText, 'hmm')
      assert.equal(result.final.stopReason, 'eos')
      // 100 prompt + 30 completion − 10 thinking: what the next request carries
      assert.deepEqual(result.final.stats, { promptTokens: 100, generatedTokens: 20, cacheTokens: 120 })
      assert.equal(lines.length, 1)
      assert.deepEqual(lines[0].response?.usage, { prompt: 100, completion: 30, reasoning: 10, cached: 0 })
      assert.equal(lines[0].round, 0)
      assert.equal(lines[0].kind, 'streaming')
    }
  )
})

test('a length stop is a cut-off; unparseable arguments are a tool error, not infra', async () => {
  await withFake([answer({ calls: [{ id: 'c1', name: 'x', args: ['{"a": '] }], finish: 'length' })], async ({ round }) => {
    const result = await round.port(request(), io())
    assert.equal(result.final.stopReason, 'length')
    assert.deepEqual(result.final.toolCalls, [])
    assert.equal(result.final.toolErrors?.[0].code, 'PARSE_ERROR')
    assert.equal(round.report().infra.ok, true)
  })
})

test('a 503 is retried and the restarted round replaces what the failed send streamed', async () => {
  const resets = { count: 0 }
  await withFake([{ status: 503, body: 'busy' }, answer({ content: ['ok'] })], async ({ round, lines }) => {
    const result = await round.port(request(), io([], resets))
    assert.equal(result.contentText, 'ok')
    assert.equal(resets.count, 1)
    assert.deepEqual(lines.map((line) => [line.try, line.error === null]), [[0, false], [1, true]])
    assert.equal(round.report().requests, 1)
    assert.equal(round.report().infra.ok, true)
  })
})

test('a failure that outlasts the retries is an infra reason (control then labels the attempt INFRA)', async () => {
  await withFake([{ status: 500 }, { drop: true }, { status: 502 }], async ({ round, lines }) => {
    await assert.rejects(round.port(request(), io()))
    assert.equal(lines.length, 3)
    const report = round.report()
    assert.equal(report.infra.ok, false)
    assert.match(report.infra.reasons[0], /round 0.*HTTP 502/)
  })
})

test('a 400 is not retried', async () => {
  await withFake([{ status: 400, body: '{"error":"invalid request"}' }], async ({ round, requests }) => {
    await assert.rejects(round.port(request(), io()), /HTTP 400/)
    assert.equal(requests.length, 1)
    assert.match(round.report().infra.reasons[0], /invalid request/)
  })
})

test('no answer in time is infra', async () => {
  await withFake([{ stallMs: 500 }, { stallMs: 500 }, { stallMs: 500 }], async ({ round }) => {
    await assert.rejects(round.port(request(), io()), /no answer within 50 ms/)
  }, {}, 50)
})

test('an abort ends the round without an infra reason', async () => {
  await withFake([{ stallMs: 1_000 }], async ({ round }) => {
    const controller = new AbortController()
    const sent = round.port(request(), { ...io(), signal: controller.signal as unknown as ModelRoundIo['signal'] })
    setTimeout(() => controller.abort(), 20)
    await assert.rejects(sent, /aborted/)
    assert.equal(round.report().infra.ok, true)
  })
})

test('the budget stops the run before the next request, and is not infra', async () => {
  await withFake([answer(), answer()], async ({ round, requests }) => {
    await round.port(request(), io())
    await round.port(request({ round: 1 }), io())
    await assert.rejects(round.port(request({ round: 2 }), io()), /budget reached: 2 requests/)
    assert.equal(requests.length, 2)
    assert.match(round.report().budgetHit ?? '', /budget reached/)
    assert.equal(round.report().infra.ok, true)
  }, { budget: { requests: 2, tokens: 100_000 } })
})

test('a summary is one tool-less request, logged as such', async () => {
  await withFake([answer({ content: ['## Objective\n- x'] })], async ({ round, requests, lines }) => {
    assert.equal(await round.summary('Summarize this.'), '## Objective\n- x')
    assert.deepEqual(requests[0].body.messages, [{ role: 'user', content: 'Summarize this.' }])
    assert.equal('tools' in requests[0].body, false)
    assert.equal(lines[0].kind, 'summary')
    assert.equal(lines[0].round, null)
  })
})

test('the key is never in the log', async () => {
  await withFake([{ status: 500 }, answer()], async ({ round, lines }) => {
    await round.port(request(), io())
    assert.equal(JSON.stringify(lines).includes(KEY), false)
  })
})

test('the real endpoint refuses any host but Bitdeer, and a missing key', () => {
  assert.throws(() => bitdeerEndpoint({ BITDEER_API_KEY: 'k', BITDEER_BASE_URL: 'https://evil.example/v1' }), /refusing to send the Bitdeer key to evil.example/)
  assert.throws(() => bitdeerEndpoint({ BITDEER_API_KEY: ' ' }), /BITDEER_API_KEY is not set/)
  assert.deepEqual(bitdeerEndpoint({ BITDEER_API_KEY: 'k' }), { baseUrl: 'https://api-inference.bitdeer.ai/v1', apiKey: 'k' })
})

test('through the model proxy no authorization header is sent: the proxy adds the key', async () => {
  const fake = await startFakeOpenai([answer({ content: ['ok'] })])
  try {
    const round = openaiRound(model, {
      endpoint: proxyEndpoint(`${fake.url}/`),
      log: { attempt: 'a1', write: () => {} },
      backoffMs: 1,
      timeoutMs: 5_000
    })
    await round.port(request(), io())
    assert.equal(fake.requests.length, 1)
    assert.equal(fake.requests[0]!.authorization, undefined)
  } finally {
    await fake.close()
  }
})

test('end to end through the harness: a tool call, its result, then the answer, stamped with the world date', async () => {
  const calls: unknown[] = []
  const add: ToolDefinition = {
    name: 'add',
    description: 'Add two numbers.',
    parameters: { type: 'object', properties: { a: { type: 'number' }, b: { type: 'number' } }, required: ['a', 'b'] },
    toolset: null,
    autoApprove: true,
    effect: () => 'read',
    execute: async (args) => {
      calls.push(args)
      return { sum: Number(args.a) + Number(args.b) }
    }
  }
  await withFake(
    [answer({ calls: [{ id: 'c1', name: 'add', args: ['{"a": 2, ', '"b": 3}'] }] }), answer({ content: ['The sum is 5.'] })],
    async ({ round, requests }) => {
      const harness = new Harness()
      let text = ''
      try {
        for await (const event of harness.completion({
          model: model.student,
          agent: { ctxSize: model.ctxSize },
          messages: [{ role: 'user', content: 'What is 2 + 3?' }],
          tools: [add],
          modelRound: round.port,
          now: frozenClock('2026-12-03', '10:00:00').now
        })) {
          if (event.type === 'content') text += event.text
        }
      } finally {
        await harness.close()
      }

      assert.deepEqual(calls, [{ a: 2, b: 3 }])
      assert.match(text, /The sum is 5\./)
      const first = requests[0].body.messages as { role: string; content: string }[]
      const user = first.filter((message) => message.role === 'user').at(-1)?.content ?? ''
      assert.match(user, /\[Current local time: Thursday 2026-12-03 10:00:00 /, 'the frozen clock, not the machine')
      const second = requests[1].body.messages as { role: string; tool_call_id?: string; content: string }[]
      const result = second.find((message) => message.role === 'tool')
      assert.equal(result?.tool_call_id, 'c1')
      assert.match(result?.content ?? '', /"sum":5/)
    }
  )
})
