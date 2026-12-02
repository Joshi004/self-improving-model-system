// A first check that qvac-harness works from SIMS: one plain chat, then one task the
// model must solve with tools. Runs a local GGUF (Qwen3.5-2B from ~/.qvac/models).
//
//   cd SIMS && nvm use && node experiments/01-hello-harness.ts

import { Harness, QWEN_35_2B } from '../vendor/qvac-harness/index.ts'
import type { CompletionEvent, ToolDefinition } from '../vendor/qvac-harness/index.ts'

const model = QWEN_35_2B
const harness = new Harness()

// Part 1 -------------------------------------------------------------------------------
console.log(`\n=== Part 1: plain chat (${model}) ===`)
for await (const event of harness.completion({
  model,
  messages: [{ role: 'user', content: 'Reply with one word: hi' }]
})) {
  show(event)
}

// Part 2 -------------------------------------------------------------------------------
// The "environment" is this in-memory list. Later it is an MCP server in Docker.
const tasks = [
  { id: 1, title: 'Pay rent', due: '2026-11-30', done: false },
  { id: 2, title: 'Book dentist', due: '2026-12-20', done: false },
  { id: 3, title: 'Renew passport', due: '2026-11-15', done: false }
]

const listTasks: ToolDefinition = {
  name: 'list_tasks',
  description: 'List every task with its id, title, due date (YYYY-MM-DD) and whether it is done.',
  toolset: null,
  parameters: { type: 'object', properties: {} },
  effect: () => 'read',
  execute: async () => ({ content: JSON.stringify(tasks) })
}

const completeTask: ToolDefinition = {
  name: 'complete_task',
  description: 'Mark one task as done.',
  toolset: null,
  parameters: {
    type: 'object',
    properties: { task_id: { type: 'integer' } },
    required: ['task_id']
  },
  effect: () => 'write',
  execute: async (args) => {
    const task = tasks.find((t) => t.id === Number(args.task_id))
    if (!task) return { content: JSON.stringify({ error: `no task ${args.task_id}` }) }
    task.done = true
    return { content: JSON.stringify({ ok: true, id: task.id }) }
  }
}

console.log(`\n=== Part 2: a task with tools ===`)
for await (const event of harness.completion({
  model,
  messages: [
    {
      role: 'user',
      content: 'Today is 2026-12-03. Mark every overdue task (due before today) as done.'
    }
  ],
  tools: [listTasks, completeTask],
  // writes ask first; a real host would ask the user, here we log and allow
  approve: async (call) => {
    console.log(`  [approve] ${call.name} ${JSON.stringify(call.arguments)} -> yes`)
    return true
  }
})) {
  show(event)
}

// The verifier: did the environment end in the right state?
const expected = [1, 3]
const done = tasks.filter((t) => t.done).map((t) => t.id)
const pass = JSON.stringify(done) === JSON.stringify(expected)
console.log(`\nverifier: done=${JSON.stringify(done)} expected=${JSON.stringify(expected)} -> ${pass ? 'PASS' : 'FAIL'}`)

await harness.close()
process.exit(0)

function show(event: CompletionEvent): void {
  switch (event.type) {
    case 'content':
      process.stdout.write(event.text)
      break
    case 'tool-call':
      console.log(`\n  [tool-call]   ${event.name} ${JSON.stringify(event.args)}`)
      break
    case 'tool-result':
      console.log(`  [tool-result] ${event.name} -> ${JSON.stringify(event.result).slice(0, 160)}`)
      break
    case 'metrics':
      console.log(
        `\n  [metrics] ${event.totalTokens} tokens, ${event.durationMs} ms` +
          (event.tokensPerSecond ? `, ${event.tokensPerSecond.toFixed(1)} tok/s` : '')
      )
      break
    case 'error':
      console.log(`\n  [error] ${event.code ?? ''} ${event.message}`)
      break
  }
}
