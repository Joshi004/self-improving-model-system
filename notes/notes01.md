# Notes 01: Trajectory framework, model access, qvac-harness

Written 2026-12-02, covering discussions on 2026-12-01 and 2026-12-02.
Paths to qvac-harness are relative to this file (`../../qvac-harness/`).

---

## 1. Goal

- **Long-term:** SIMS, a self-improving LLM loop based on Yang et al. 2026 (`2603.25681v3.pdf`): data acquisition → selection → optimization → inference refinement → evaluation.
- **Short-term:** a framework that generates **agentic trajectories**, modelled on H Company's Holo4 "Agentic Task Factory". It becomes the data acquisition and selection stages of the long-term loop.
- **Deployment target (decided 2026-12-02):** the model being improved runs **inside qvac-harness**, either as a local GGUF or as a remote-hosted model.
- **Training approach:** a strong remote model (the teacher, GLM-5.3 for now) generates trajectories. Smaller models (the students) are fine-tuned on them and made to run well in qvac-harness. This is distillation; the paper's self-improvement loop (the student producing its own data) comes later.

---

## 2. H Company's Holo4 Agentic Task Factory

What they built (from their published description; **no factory code is public**):

1. **Input:** documentation only: product docs, screenshots of real sites, self-hosted or desktop software.
2. **Build:** coding agents create the environment, the tasks and a verifier for each task.
3. **Verifier gates.** A task is kept only if:
   - the verifier **fails** on the untouched starting state,
   - it **passes** on the correct end state,
   - it **rejects every near miss**,
   - an agent has actually **solved it through the real interface**.

   Failures go back to be audited and hardened.
4. **Run:** a Docker image per task. Scored on what changed in the app's state, or on which tools were called. Touching things it shouldn't is penalised.
5. **Scale:** about 10,000 tasks: roughly 40% web, 30% MCP (tool servers), 30% desktop.

Training:
- SFT on 127B tokens, about three quarters of it successful factory trajectories.
- Online RL with prime-rl to train two LoRA adapters (desktop and web; terminal, MCP and API), then merged into one model.

Public:
- Weights: 35B under Apache 2.0; 27B non-commercial.
- 7,366 benchmark trajectories, which are not training data.
- The `hai-agents` SDK.

Not public: the factory, the verifiers, the training code, which models built the environments, and the RL algorithm.

**The idea worth copying is the verifier gates.** They are an automated defence against reward hacking.

Sources:
- https://hcompany.ai/newsroom/holo4
- https://huggingface.co/datasets/Hcompany/trajectories
- https://huggingface.co/Hcompany/Holo4-35B-A3B

---

## 3. SIMS trajectory framework: architecture and plan

### Architecture

```
 Model endpoint (Bitdeer GLM-5.3 now; vLLM on the H100 later)
            ▲  OpenAI-style chat + tool calling
┌───────────┴─────────────────── Runner machine (CPU, Docker) ───────────────────┐
│ Task Factory ──► Task store ──► Orchestrator ──► Harness (agent loop)           │
│ (later)          specs +        N tasks ×          │ tools over MCP             │
│                  verifiers      K attempts         ▼                            │
│                       │     ┌── Docker container, one per attempt ──┐           │
│                       └────►│ App + data                            │           │
│                             │ MCP server   ◄── agent sees this      │           │
│                             │ Control API  ◄── reset/snapshot/verify│           │
│                             │                  (hidden from agent)  │           │
│                             └───────────────────────────────────────┘           │
│                 Trajectory store ──► filter ──► SFT / RL data                  │
└──────────────────────────────────────────────────────────────────────────────────┘
```

| From → To | How |
|---|---|
| Harness → model | OpenAI-style chat API with tool calling |
| Harness → environment | MCP over HTTP |
| Orchestrator → environment | A separate control API (`reset`, `snapshot`, `verify`) the agent can't reach |
| Orchestrator → harness | A plain function call at first; a queue later if needed |
| Storage | One JSON file per trajectory, plus an index |

### Incremental steps (each ends with a check that must pass)

| Step | What | Check |
|---|---|---|
| 0 | Plumbing: repo, model access, tool calling works | ✅ Done: `uv run python -m sims.check` → ALL OK |
| 1 | One environment (to-do app on SQLite + MCP server, 4–5 tools), one hand-written task, a verifier, a trajectory recorder. No Docker. | The trajectory reads end to end; the verifier's verdict is correct |
| 2 | Verifier gates: starting state, correct end state, 2–3 near misses per task | Gate tests pass; verifier signed off |
| 3 | Docker: environment image, hidden control port, reset | 10 runs start identically; the agent can't reach the control port |
| 4 | Batches: N tasks × K attempts; 15–20 tasks over 2 environments | 200 attempts; pass rate per task; 20 trajectories read by hand |
| 5 | Factory v1: generated tasks, verifiers and near misses for a fixed environment, filtered by the gates | Hand-check 20 generated tasks |
| 6 | Factory v2: generated environments from a spec | One environment built from a spec alone |
| 7 | Training data: SFT export, de-duplication, held-out environments | One fine-tuning round improves held-out results |
| 8 | Close the loop: on-policy RL (verl multi-turn or prime-rl) | — |

Later: web environments (a browser in the container), then desktop (VNC).

### Planned repo layout

```
envs/<name>/        Dockerfile, app, mcp_server.py, control_api.py, seed data
tasks/<env>/<id>/   task.yaml, verifier.py, golden/, near_miss/
harness/            adapter to the harness
runner/             orchestrator, trajectory schema
factory/            (step 5+)
data/               trajectories (git-ignored)
```

### Record on every trajectory from day one

- Exact messages sent, including the system prompt and tool definitions
- Every tool call and result: **both the model's raw call and any repaired version**
- Model name, response ID, sampling settings, and the raw response (`ChatResponse.raw`)
- Environment image ID and task version; harness version and commit
- Verifier result and token usage
- The student profile used (section 9)

---

## 4. Model access (built and working)

| | Bitdeer GLM-5.3 | Self-hosted Qwen3.8-27B (GPU gateway) |
|---|---|---|
| Client | `sims.models.bitdeer.BitdeerClient` | `sims.models.gateway.GatewayClient` |
| Protocol | OpenAI chat completions | Queued job: submit → poll → download |
| Tool calling | **Native** | **None**; only `json_schema` |
| Latency | ~0.3–2 s per turn | Seconds once warm; 3–10 min cold start; stops after 20 idle min |
| Cost / limits | Paid per token; SIMS's own key; concurrency 4 | Free; one H100 shared with VisioStudio (max 8 concurrent) |
| Use | Steps 1–6 (agent runs, building environments) | Later steps, once it has a tool-calling endpoint |

- Reached through the VisioStudio SSH tunnel at `localhost:18012` (launchd service `com.visiostudio.gpu-tunnel`; shared, so ask before restarting it).
- Config comes only from `SIMS/.env`: `BITDEER_API_KEY`, `BITDEER_BASE_URL`, `BITDEER_MODEL`, `BITDEER_MAX_CONCURRENCY`, `GPU_API_BASE_URL`.
- The Bitdeer key is only ever sent to `api-inference.bitdeer.ai` (a guard in the client).
- Skill: `.claude/skills/model-access/SKILL.md`.
- Bitdeer test results:
  - two correct parallel tool calls, then a correct final answer after the tool results;
  - 1.6 s and 0.36 s per turn;
  - returns reasoning;
  - prefix caching works (192 of 305 input tokens cached).

Cautions:
- **Cost:** every step resends the whole conversation (~100K input tokens per 20-step attempt). Add a spending cap to the runner ($10 suggested for development).
- **Terms:** check GLM-5.3's licence and Bitdeer's terms before training on its outputs.
- **Model drift:** a hosted model can change; record the model name and response ID.
- **Self-hosted Qwen:** needs an OpenAI-style tool-calling endpoint (e.g. vLLM with the right tool parser) before it can drive agents.

---

## 5. Harnesses and qvac-harness

### What a harness does

A model only turns text into text. The harness:
1. builds the prompt (system prompt, tools),
2. calls the model,
3. reads the reply (answer or tool call),
4. checks and approves the call, then runs it,
5. puts the result back and repeats,
6. decides when to stop,
7. logs everything.

Harnesses differ in where the model runs, which tools are built in, how mistakes are handled, safety, and what gets recorded.

**A model learns the habits of the harness it was trained in:** its system prompt, tool names and descriptions, result formatting, trimming and summaries. So trajectories for a model that will run in qvac-harness should be recorded **inside qvac-harness**. Matching at the message level is enough, because each model's chat template is applied at training time.

### qvac-harness at a glance

- Tether's general agent runtime (TypeScript on Node / Bare; Apache-2.0; nightly releases). Used in QVAC, Keet and mobile.
- Runs models **locally as GGUF through llama.cpp, inside the same process**.
- **Not limited to small models.** The catalogue goes up to Qwen3.8-27B and Qwen3.6-35B-A3B. The real limits:
  1. The model must fit on the device.
  2. There is no remote-API connection yet.
- Much of its design is about making 2B–9B models usable on laptops and phones.

Running the model itself gives it abilities a remote harness lacks:

| Ability | Meaning |
|---|---|
| Grammar-constrained decoding | The model can only write valid tool-call text |
| Its own tool-call parsing | It knows each model family's format (`qwen35`, `gemma4`, `harmony`, `dsml`, `pythonic`, fallback `hermes`) and finds calls in raw text |
| KV-cache control | Keeps each chat's working memory between rounds and runs |
| Slots | Several conversations at once on one loaded model |
| Memory planning | Works out the context size that fits the device before loading |

Other features:
- hooks; plugins; subagents and handoffs; plans and goals;
- sandboxes (seatbelt, bwrap, appcontainer, VM);
- run log with resume;
- benchmarks in `bench/` (BFCL, τ²-bench, Terminal-Bench).

### Comparison

| | qvac-harness | Codex CLI | SIMS's own loop |
|---|---|---|---|
| Purpose | General assistant agents in apps | Coding agent in a terminal | Generating and recording trajectories |
| Model location | On device (GGUF) | Remote API | Remote API |
| Fixing model mistakes | Heavy | Light | None (raw behaviour wanted) |
| Language | TypeScript | Rust | Python |

### Tools in qvac-harness (from the code)

| Group | Tools |
|---|---|
| Files (granted folders only) | `read_file`, `write_file`, `edit_file`, `edit_many`, `insert_text`, `list_dir`, `glob`, `grep`, `make_dir`, `copy_file`, `move_file`, `trash_file`, `attach` |
| Office / PDF | `docx`, `xlsx`, `pptx`, `pdf`, `compare_documents` |
| Code | `exec` (sandboxed shell), `python` (Pyodide), `run_code`, `shell`, `shell_jobs`, `lsp` |
| Web | `web_fetch`, `web_search`, `http_request` |
| External tools | MCP plugin: each server tool by name (`<server>__<tool>`); generic `mcp_call` only with `generic: true` |
| Agents | `delegate`, `transfer_to_agent`, `update_plan`, `skill`, `tool_search`, `ask_user` |
| Media | `generate_image`, `edit_image`, `generate_music`, speech, `translate`, `create_chart`, `draw_diagram` |
| Other | `knowledge_search`, `weather_lookup`, `ask_team`, `team_send`, `team_wait` |

For SIMS, the **MCP plugin** connects to our environments. Each environment tool appears by name as `<server>__<tool>` (e.g. `todo__complete_task`), and every MCP tool asks the `approve` callback. *(Corrected 2026-12-02: an earlier version said `mcp_call`.)* Note that small models get most tools **hidden behind `tool_search`**.

---

## 6. How qvac-harness repairs model mistakes

**Principle: the harness never guesses meaning.** It fixes only what the tool's schema makes certain. Anything that needs judgement goes back to the model as an error, and the model fixes it next turn.

| Layer | What | Where |
|---|---|---|
| 1. Prevent (local only) | Grammar makes invalid tool names impossible to write. Unconfirmed whether parameter names are locked too. | llama.cpp grammar |
| 2. Recover hidden calls | Finds `<function=NAME>…</function>` in plain text; accepts only known tool names | `lib/helpers/tool-call-markup/recover.ts` |
| 3. Fix argument types | `"7"`→7, `"True"`→true, enum case (only with exactly one match), JSON-in-a-string via `jsonrepair`, `"null"` on an optional field → removed. **Only walks declared parameters; never renames keys.** | `lib/hooks/built-in/arg-repair.ts` (`ArgRepairHook`) |
| 4. Re-ask | Narrated call ("let me look it up" with no call) → asks again and requires a call. Mute → nudge or restated goal. Malformed → retry the round. | `lib/machine/completion/actions/retry-round.ts` |
| 5. Clear errors back | `unknown tool: X`; "X needs the Y skill"; "the result of this exact call is already above"; "Did you mean…?" for paths, matched against files that exist | `inspecting.ts`, `lib/tools/fs/suggest.ts` |

**A wrong parameter name** (`task` instead of `task_id`) is not renamed. The tool errors with "task_id is required", the model reads the error and calls again correctly.

Implications for SIMS:
- With large remote models, layers 1–3 rarely trigger; layers 4–5 work with any model.
- **Record both the raw and the repaired call**, plus a list of repairs.
- At export, choose: train on repaired calls, drop repaired trajectories, or remove failed attempts.
- For small models, the **repair rate is a quality metric**. It should fall as the model improves.
- Possible extra hook: "did you mean" for unknown parameter keys (edit distance against the schema's properties), returned as an error rather than an automatic rename.

---

## 7. Connecting remote models to qvac-harness

### The existing seam: `modelRound` (use this)

- `CompletionArgs.modelRound` / `CompletionContext.modelRound` takes a `ModelRoundPort`.
- It's documented in `../../qvac-harness/docs/decisions/2026-10-19-a-remote-host-serves-the-model-round.md`, with types in `../../qvac-harness/lib/capabilities/completion-engine/model-round.ts` and tests in `../../qvac-harness/test/completion-model-round.ts`.
- One `if` in `lib/capabilities/completion-engine/actors/stream.ts` (`runRound`) sends each generating and wrap-up round to the port instead of the local model. **Without `modelRound`, the local path is untouched.**
- Already used for qvac's own "another device serves the model" setup, and works across processes (`RoundPort` / `RoundHost`).
- It's a runtime binding: a resumed run must be given the port again. Otherwise it pauses ("Supply runtime callbacks: modelRound") rather than silently switching to a local model.

The engine flow:
1. Prompt building, which stays in the harness.
2. The `ModelRoundRequest`, holding the full rendered history and tools, goes to the port.
3. The port calls the remote endpoint and returns a `ModelRoundResult`.
4. Back in the harness: calls recovered from text, unknown tools refused, call IDs, hooks (including ArgRepair), approvals and policy, running tools (MCP), run log, resume.

### Port ↔ OpenAI mapping

| Harness side | OpenAI side |
|---|---|
| `history` (already fully rendered) | `messages`: `toolCalls`→`tool_calls` (arguments as a JSON string), `toolCallId`→`tool_call_id` |
| `tools` | `tools: [{type:"function", function}]` |
| `generationParams` (incl. a forced `tool_choice`) | `temperature`, `max_tokens`, `tool_choice:"required"`, reasoning flags |
| `unforced` | Retry settings if the server refuses a forced tool call (the port's job) |
| `responseFormat` | `response_format` |
| `io.emit({type:'content' or 'thinking'})` | Streamed text and reasoning chunks (GLM `reasoning_content`) |
| `io.signal` | Abort the HTTP request |
| `io.retake()` | Before retrying after text has streamed |
| Result `{contentText, final:{contentText, toolCalls:[{id,name,arguments}], raw:{fullText}, stats}}` | From the finished stream; `usage` fills `stats` |
| Overflow | Raise `CONTEXT_WINDOW_EXCEEDED` |
| `cacheKey`, `toolDialect`, `load` | Ignored (the server caches and parses tool calls itself) |

Estimated size: about 300–400 lines of TypeScript, plus tests in the existing fake-host style.

### What the remote path skips

| Local feature | Remote path |
|---|---|
| Grammar | Gone; the server's tool parser instead. Recovery of tool calls from text still runs. |
| Fold, context ladder | **Not run** ("no ladder, fold or forced-call fallback here") |
| Forced-call fallback | The port's job |
| KV cache, seeding, slots | The server's automatic prefix caching |
| Memory fit, loading | Not needed |
| Hooks, policy, MCP, run log, resume | **Kept** |

### Known gap (unverified; `node_modules` not installed)

`Harness.completion` (the full product) still runs runtime setup first (`lib/residency/completion-runtime.ts`):
- `resolveCtxSize` loads the QVAC SDK and looks the model name up in the registry. An unknown name like `zai-org/GLM-5.3` probably fails.
  - Workaround: set `agent.ctxSize`, which makes it return early.
  - Better: use the **student's** catalogue name (section 8).
- The per-model skills catalogue and capability profile are also built from the model name.

`CompletionEngine.run(sdk, {modelRound})` (engine only, as the tests use it) skips residency entirely.

### Options considered

| Option | Verdict |
|---|---|
| A. `modelRound` port | ✅ Use. The existing seam, tested, and local behaviour untouched. |
| B. A fake remote `CompletionSdk` through `acquireRound` | ❌ Rejected in qvac's ADR. That seam is token-by-token, and the model pool expects a GGUF to load and fit. **My earlier suggestion; withdrawn.** |
| C. Remote models as entries in the model pool or catalogue | ❌ Touches memory sizing, fit, catalogue and downloads |
| D. Fork the main loop | ❌ Drift and manual porting |

### Where the code lives

- **Phase 1 (no harness changes):** `SIMS/runner-ts/`
  - `openai-round.ts`: the port.
  - `run-task.ts`: `new Harness({plugins:[McpPlugin → env MCP address]}).completion({model, agent:{ctxSize}, modelRound})`, writing events, requests and responses into trajectory JSON.
  - The Python side starts environments, calls the runner, verifies and stores.
  - qvac-harness is a **pinned dependency, never copied**.
- **Phase 2:** contribute upstream as an opt-in named entry (e.g. `@qvac/harness/openai-round`), with tests and a BFCL / τ² parity check (local GGUF vs vLLM-served).
  - Follows their CLAUDE.md rule: new behaviour is opt-in and nothing existing changes.
  - Apache-2.0 allows a fork; keep LICENSE/NOTICE and check with Tether where it should live. Contributing upstream avoids a fork altogether.

### How other harnesses handle remote models

- **Codex CLI:** configured providers (base URL, API-key environment variable, wire API). As I understand it; check its docs.
- **Claude Code:** the Anthropic API, which can be pointed at a cloud provider or gateway.
- **Cursor:** closed source; requests route through Cursor's servers, with options for your own keys.

All of them use a thin provider adapter (messages and tools in; streamed text and structured tool calls out). None have grammar or KV-cache control.

---

## 8. Context management in qvac-harness

From cheapest to most drastic:

| # | Step | When | What |
|---|---|---|---|
| 1 | Cap tool results | Always, while rendering | See below |
| 2 | Fold (summarise) | Before a round when nearly full, or after an overflow | Older parts replaced by one summary turn written by the same model |
| 3 | Ladder | An overflow the fold couldn't fix | Drops older user turns, then cuts old tool results (`[tool result truncated for context]`) |
| 4 | Give up | Nothing fits | `CONTEXT_WINDOW_EXCEEDED` |

### Tool-result capping: the model sees the trimmed version

- `toolResultTurn` (`lib/capabilities/tool-turns/result-turn.ts`) is the single place a result becomes model text, and it trims there.
- **The original result object is unchanged** and goes to the app or UI (`tool-result` event) and the run log.
- Rules:
  - Text over 65,536 chars: long string values are cut, keeping the start and end with a marker.
  - MCP and HTTP responses: cut to **half the remaining room** in the window (counted at one char per token, minimum 2,048 chars). The result says so (`truncated`, kept / total, "say so in your reply").
  - Long shell output: the whole stream is saved to a run-scoped file, with a `read_files path=… startLine=…` pointer so the model can read the middle.
- The point is protecting a small model's window, not tidying the display.

### When a fold happens (`lib/fold/index.ts`)

- After each round, the harness reads `cacheTokens` (tokens held from earlier rounds; excludes thinking) and `ctxSize`.
- It folds when `cacheTokens ≥ ctxSize × ratio`, or when the last round stopped at `length` (ran out of room).
- Tiers, fixed in code (`Fold.TIERS`; not settable per run):

| Window | Ratio | e.g. folds at |
|---|---|---|
| < 12,288 | 0.75 | 8K → 6.1K |
| < 16,384 | 0.82 | — |
| < 32,768 | 0.85 | 16K → 13.9K; 20K → 17K |
| < 65,536 | 0.90 | 32K → 29.5K |
| ≥ 65,536 | 0.95 | — |
| < 4,096 | never folds (`Fold.FLOOR`) | — |

### Two kinds of fold (tried in this order, each once per round)

1. **Chat fold:** summarises older *user turns* in a multi-turn chat and keeps the last one. Emits `fold` events; the app stores the summary.
2. **In-run fold:** within one task, summarises the rounds after the task message. Emits no event, but the summary request is in the run log.
   - **Kept as is:** the task turn, the latest goal round, the latest plan round, rounds containing `tool_search` results or loaded skill bodies, and the **last 2 rounds** (`Fold.KEEP_ROUNDS`).
   - Everything else becomes one user turn starting `[Summary of the earlier conversation in this chat, written by another model. Treat it as established context, not as a new request.]`. The prefix stops small models treating it as a new request.

### How the summary is written

- A separate call to the same model: no tools, no reasoning, no KV cache.
- Fixed four sections: `## Objective`, `## Facts and decisions`, `## State`, `## Next steps`.
- At most 3 bullets per section, at most 15 words per bullet; names, numbers and paths kept exactly.
- Rejected if not shorter than what it replaces. If the summary request overflows, it summarises half as much and retries.
- An existing summary is carried into the new one.

### Why a fold can fail and the ladder is needed

The word limit caps the summary's **output**, but the summarizer must **read** its whole input, and the fold always keeps some content word for word.

Refusal reasons:
- `below-floor`: window under 4,096
- `nothing-to-fold`: e.g. the first round of a task
- `already-compacted`
- `no-summary`: empty answer, error, or the input overflows even after halving
- `summary-not-smaller`
- `no-id`: chat fold only

Typical case: **one huge tool result in the latest round**. The last 2 rounds are kept, so summarising can't remove it.

### KV cache

- To generate, a model needs key and value vectors for every earlier token. Computing them is the expensive "prefill". The KV cache stores them.
- **It is not part of the model.** It's per-conversation working memory held by the inference engine (llama.cpp) in RAM or VRAM, and valid only for an exact prefix.
- **Locally**, qvac-harness controls it: a saved cache per chat key (`{cacheKey}/{modelId}/{config}`), a pre-filled system prompt (`seedFrom`, `prefill`), and the key deleted after a fold. This matters a lot on CPU or phone.
- **Remotely**, the server does automatic prefix caching (shown as `cached_tokens`). A fold just means one cache miss: a slower, more expensive request.

### Why remote rounds don't fold (an accident of design, not a limit)

- The remote design targets *another qvac device* serving the model. The task's side has the history but no token readings; the serving side has the readings but not the history or fold settings ("The host has no fold").
- Folding remotely is hardly harmful: rare with big windows, one cache miss, and better than a hard overflow error.
- Making it work needs:
  1. the port to report `stats.cacheTokens`;
  2. a small opt-in change so the fold runs on the task's side before sending, with the summarizer call going through the port. Active only when `modelRound` is set.

Related ADRs in `../../qvac-harness/docs/decisions/`:
- `2026-10-03-the-harness-decides-and-runs-the-fold.md`
- `2026-10-13-a-run-folds-its-own-rounds.md`
- `2026-10-02-oversized-tool-output-is-trimmed-head-and-tail.md`
- `2026-10-03-oversized-output-spills-to-a-run-scoped-file.md`
- `2026-10-23-a-tool-response-is-cut-to-the-window-and-says-so.md`

---

## 9. Distillation: the teacher acts in the student's world

### Clean actions, not clean situations

- **Clean actions** (wanted): every assistant turn trained on is correct, efficient and verified. The teacher is **not weakened**.
- **Clean situations** (the trap): only easy contexts (huge window, nothing cut, no summaries, every tool visible). An imitation-trained student meets unfamiliar situations once deployed, and errors pile up (classic imitation-learning distribution shift).

What the deployed student sees that default teacher data won't contain:

| Deployed student sees | Fix |
|---|---|
| Summary turns mid-task | Run the teacher at the student's window size, with folds happening |
| Tool results cut to "half the room left" | Report token counts in the **student's** tokens |
| Writing its own fold summaries | Keep the teacher's summary requests as training examples (narrow agent SFT can wear this skill down) |
| Tools hidden behind `tool_search`, per-model settings | Tell the harness the run's model **is the student** |
| Harness nudges and errors | Keep recovery examples; deliberately break some environments |
| Its own tool-call format (`qwen35`) | Train with the student GGUF's chat template |
| A limited thinking budget | Cap or strip the teacher's reasoning |

### The run is shaped for the student and served by the teacher

```
Harness.completion({ model: "<student catalogue name>", agent: { ctxSize: <student's deployed window> },
                     modelRound: teacherPort(GLM-5.3 or a big vLLM model) })
```

- The harness picks tools, hidden tools, skills, settings, tool-call format and window by model name (`docs/decisions/2026-10-06-an-agent-may-run-on-its-own-model.md`).
- The port quietly sends each round to the teacher.
- May also get past the model-lookup gap in section 7 (to verify).

### Data mix

| Part | Purpose | Trained on |
|---|---|---|
| Most: clean runs with the student's tool list and settings | Core skill | All assistant turns |
| Some long runs at the student's window (folds, cut results) | Coping with deployment limits | All assistant turns, including after a summary |
| Recovery examples (tool errors, broken environments, nudges) | Getting back on track | **Only** the correct recovery turn; wrong turns are context only (masked) |
| Summary examples | The student's own fold | The teacher's summary per fold request |

- The proportions are empirical. Start with clean runs only (steps 1–3), evaluate the student **as a GGUF in qvac-harness locally**, and add student-condition data only if failures cluster around summaries, cut results or hidden tools.
- **Training examples come from the run log**, which records every model request with its exact history (`docs/decisions/2026-10-03-every-model-request-is-in-the-run-log.md`). Each request plus the teacher's reply = one example, with loss on the assistant turn only. Summary requests become summarisation examples automatically. Only verified trajectories are exported.

### The full loop

```
task factory → env (Docker+MCP) → qvac-harness run as STUDENT, served by TEACHER → run log
  → verifier passes? → SFT data (+ summaries, + recovery turns) → fine-tune student → GGUF
  → same tasks in qvac-harness LOCALLY → failures → new tasks
```

---

## 10. Student profiles (configurable context limits)

"Compress after 20K with GLM" is nearly equivalent to the student, if:

1. **Tokens are counted with the student's tokenizer.** GLM and Qwen counts differ by ~10–20%, more for code or non-English text.
2. **The window size is set, not a fixed compression point.** The harness's tier rule then compresses where the deployed student would.
3. **The window drives everything:** fold, tool-result caps, ladder and output room. Not just compression.

The one difference: GLM writes better summaries than the student would. That's good for clean training data.

Profile format (each run = one task × one profile; the profile is recorded on each trajectory):

```yaml
# profiles/qwen35-4b-phone.yaml
student:
  model: Qwen3.5-4B            # harness shapes the run for this model
  ctx_size: 16384              # deployed window
  tokenizer: Qwen/Qwen3.5-4B   # all token counts use this
  max_reasoning_tokens: 1024
teacher:
  provider: bitdeer
  model: zai-org/GLM-5.3
# profiles/qwen38-27b-laptop.yaml → ctx_size 32768, own tokenizer
# profiles/unlimited.yaml         → no student limits; baseline clean runs
```

Phased rollout:

| Step | What | Compresses? |
|---|---|---|
| 1 (now) | SIMS Python loop on Bitdeer; profiles from the start; measure each trajectory with the student's tokenizer (Python `tokenizers`) and **mark or drop** ones over the window | No |
| 2 | qvac-harness test: port + student model name + `ctxSize` + student-token stats → tool caps and tool hiding match the student | Not yet |
| 3 | Opt-in upstream change: fold on remote rounds | **Yes** |

Don't copy the fold logic into SIMS's Python. It would drift from the harness.

---

## 11. Status, open items, next steps

### Done
- SIMS repo (git initialised, nothing committed):
  - `.gitignore`, `.env.example`, `pyproject.toml`
  - `src/sims/config.py`, `src/sims/models/bitdeer.py`, `src/sims/models/gateway.py`, `src/sims/check.py`
  - `.claude/skills/model-access/SKILL.md`
- Connectivity check passes (Bitdeer tool-call round trip + gateway health).

### Decisions
- GLM-5.3 on Bitdeer as the teacher for now, with SIMS's own key; the VisioStudio tunnel is shared.
- The target model runs inside qvac-harness (GGUF or remote).
- Remote integration via `modelRound`, additive and opt-in; qvac-harness is a dependency, not a copy.

### Open
- Which student models, and the deployed window for each (e.g. 16K phone, 32K laptop)? Needed to write the first profiles.
- Spending cap amount ($10 suggested for development).
- GLM-5.3 and Bitdeer terms for training on outputs.
- Whether `ArgRepairHook` can be switched off per run.
- Whether grammar also locks parameter names.
- The qvac test questions:
  - Does the student-name + `ctxSize` approach pass runtime setup?
  - Do tool caps use the port's reported `cacheTokens`?
  - Does the catalogue lookup work without downloading the model?
- Self-hosted model: a tool-calling endpoint (vLLM + the right parser) before later steps.

### Next
1. Step 1: to-do app on SQLite + MCP server, one task, a verifier and the trajectory recorder, on our Python loop and `BitdeerClient`; include the profile field and a student-token measurement.
2. In parallel, a half-day qvac-harness test: install dependencies in a scratch copy, write `openai-round.ts`, run one `Harness.completion` against the MCP to-do server.
3. Possibly: write the plan as `docs/03-trajectory-framework-plan.md` and update the roadmap.
