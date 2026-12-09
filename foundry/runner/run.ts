// Foundry's runner: one attempt's model loop, and nothing else.
//
//   node foundry/runner/run.ts runs/<attempt>/spec.json
//
// Started by Foundry control (`uv run foundry run <task>`, src/foundry/attempt.py), which has already
// checked the env, reset it, read its date and written the event log's opening lines, and which
// verifies and labels the attempt after this exits. The runner never holds the control token: it
// reaches only the env's MCP door (the bridge, foundry/runner/bridge.ts) and, for a remote model,
// Bitdeer (foundry/runner/openai-round.ts): in a container through the attempt's model proxy, which
// holds the key (spec.json's `modelUrl`, foundry/runner/model-proxy.ts), on the host directly.
//
// It appends its lines to events.jsonl next to spec.json (foundry/runner/attempt.ts), the last one
// its report, and prints the model's turns to stdout as they arrive, for whoever watches.
//
// Exit code: 0 once the report is written, whatever happened in the run (control decides the label);
// 1 when there is no spec to run or the report could not be written.

import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import type { CompletionEvent } from '../../vendor/qvac-harness/index.ts'
import { runAttempt } from './attempt.ts'
import { bitdeerEndpoint, proxyEndpoint } from './bitdeer.ts'
import { EVENTS_FILE } from './events.ts'
import { readSpec, type Spec } from './spec.ts'

const specFile = process.argv[2]
if (!specFile) {
  console.error('usage: node foundry/runner/run.ts runs/<attempt>/spec.json')
  process.exit(1)
}

let spec: Spec
try {
  spec = readSpec(specFile)
} catch (err) {
  console.error(`runner: cannot read the spec: ${err instanceof Error ? err.message : String(err)}`)
  process.exit(1)
}

try {
  await runAttempt(spec, {
    logFile: new URL(EVENTS_FILE, pathToFileURL(resolve(specFile))),
    // in a container the proxy holds the key; on the host it comes from the environment control
    // started us with, and goes nowhere but Bitdeer
    endpoint: () => (spec.modelUrl ? proxyEndpoint(spec.modelUrl) : bitdeerEndpoint(process.env)),
    show,
    say: (line) => console.log(line)
  })
} catch (err) {
  console.error(`runner: cannot write the report: ${err instanceof Error ? err.message : String(err)}`)
  process.exit(1)
}

process.exit(0)

function show(event: CompletionEvent): void {
  switch (event.type) {
    case 'thinking':
      // the model's reasoning, dimmed, each line marked [think]
      process.stdout.write(`\x1b[2m${event.text.replace(/\n/g, '\n  [think] ')}\x1b[0m`)
      break
    case 'content':
      process.stdout.write(event.text)
      break
    case 'tool-call':
      console.log(`\n  [tool-call]   ${event.name} ${JSON.stringify(event.args)}`)
      break
    case 'tool-result':
      console.log(`  [tool-result] ${event.name} -> ${JSON.stringify(event.result).slice(0, 200)}`)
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
