# Trajectory Framework: Phased Plan (interim)

**Status:** interim plan as of 2026-12-09. Phases 0, 1, 1.5 and 2 are done; Phase 2.5 (the Foundry UI) is deferred; next is Phase 3. It will change as the work evolves. Each phase is outlined here and planned in detail ("zoomed in") when we start it. Decisions and background are in `notes/notes01.md` and `notes/notes02.md`.

Working style: build-and-explain (`docs/02-learning-mode-agreement.md`). You own the verifiers and the evaluation.

**Open:** how this relates to `docs/01-self-improvement-roadmap.md` (the 9-week math/GRPO plan): replaced, paused or run in parallel.

---

## Goal

Build a framework, modelled on H Company's Holo4 "Agentic Task Factory", that:

1. **creates environments** (apps in Docker) and **tasks with verifiers** that pass strict gates;
2. **runs agents on them inside qvac-harness** and records every attempt as a **trajectory**;
3. **turns the verified trajectories into training data** for small models that run in qvac-harness (as local GGUF or remote);
4. later **closes the loop**: the improved model generates its own trajectories, as in the self-improvement paper (Yang et al. 2026).

**First use:** distillation. A strong teacher (GLM-5.3 on Bitdeer for now) solves tasks in runs shaped like the student's world. Small students (e.g. Qwen3.5-2B/4B) are fine-tuned on the results and evaluated inside qvac-harness.

## Principles

- **The verifier is the source of truth.** It checks the app's final state (database or files), not what the agent says. Every verifier passes gates before use: it fails on the start state, passes on the correct end state, and rejects near misses.
- **A verifier states only the expected changes; shared code fails everything else.** `world.check()` (`src/sims/verify`) compares every table and column with the seed snapshot. The control service refuses a verifier that doesn't return its result. Every task ships `gates.json`, run by one generic test.
- **One isolated environment per attempt.** Attempts never share a database, so "compare everything with the seed" stays valid when attempts run in parallel.
- **The agent and the environment are separate.** The harness and model run outside the environment and reach it only through the agent door. Reset and verify use a hidden, token-protected control door.
- **Data must match deployment.** Trajectories are recorded **inside qvac-harness**, at a **pinned commit**, with the **student's profile** (model name, context window, tokenizer). Clean *actions*, realistic *situations*.
- **Record everything from day one:** the exact model requests, raw and repaired tool calls, harness commit, model and settings, environment and task version, verdict, token use, and profile.
- **Small steps,** each ending with a check that must pass before moving on.
- **One stack for every app,** so new environments are cheap to build and easy to generate.

## Fixed choices

| Area | Choice |
|---|---|
| Agent runtime | qvac-harness, a submodule at `vendor/qvac-harness`, pinned (`9d7193c8`); changes go on branches in `tetherto/qvac-harness` |
| SIMS code | Python (orchestrator, environments, verifiers, data) + `foundry/runner` (Node, uses the harness) |
| Environments | One Docker Compose project per app: React + TS + Vite (nginx), FastAPI, Postgres 16, a FastMCP agent door, a control API |
| Agent doors | MCP tools first, then browser as text; screenshots only if needed |
| Teacher model | GLM-5.3 on Bitdeer (OpenAI-compatible, native tool calls), through the harness's `modelRound` callback |
| Students | Small qvac models (e.g. Qwen3.5-2B/4B) as GGUF; exact models and windows to be decided |

---

## Phases

### Phase 0: Foundations ✅ done (2026-12-01 to 12-03)
- Model access: Bitdeer GLM-5.3 (tool calling checked), the GPU gateway (Qwen3.8, no tool calling), the `sims.check` command, the `model-access` skill.
- qvac-harness as a pinned submodule; Node 24.23 + Bun 1.4.4; baseline install, typecheck, all tests green (306/286/54).
- Experiment 01: a local Qwen3.5-2B solved a tool task inside the harness and the state check passed.
- **Done when:** ✅ all of the above.

### Phase 1: First environment, the to-do app as the template ✅ done (built 2026-12-03, closed 2026-12-09)
- **Built:**
  - `envs/todo/` on the fixed stack: Postgres + FastAPI (with an activity log) + a React UI that refreshes live, in Compose.
  - The MCP server (5 tools, calling the backend).
  - The control API (reset / verify / health, with a token).
  - `tasks/todo/001` and its verifier.
  - Experiment 02.
  - `envs/_template/`.
  - 26 checks in `envs/todo/tests`, including the verifier's gates.
- **Change from the plan: the MCP door is a runner bridge, not `McpPlugin` directly.** qvac-harness refuses MCP servers on localhost or private addresses (a deliberate harness ADR). The runner instead:
  - builds the tools with McpPlugin's own `listServerTools` and `serverTool`, so the model sees the same names, descriptions and `tool_search` deferral as in deployment;
  - swaps only the transport, for a fetch pinned to the one MCP URL.

  The harness's guard stays on for all other tools. We switch back to plain `McpPlugin` if Tether adds an opt-in.
- **Experiment 02 (Qwen3.5-2B, 3 runs per mode):**
  - deferred tools (the deployment default): **0/3**. The model loads `list_tasks` through `tool_search` but rarely loads `complete_task`.
  - `defer: false`: **2/3**. The failed run over-completed (the "due today" trap, plus non-overdue tasks).
  - The verifier's verdict was right in all 6 runs.
- **Done when:** you watch the model solve a task live in the UI, and the verifier (reading Postgres) gives the right verdict. ✅ (with `DEFER=0`)
- **You own:** the first verifier. Accepted 2026-12-09: you watched the task get solved and closed the phase.
- **Later option:** run the runner inside Docker for remote-teacher batches (Phase 3/4). Not for local GGUF: Docker on macOS has no GPU.

### Phase 1.5: Teacher model through the harness ✅ done (built 2026-12-05, closed 2026-12-09)
Moved ahead of Phase 2 (it was most of Phase 4): the local 2B model cannot finish most tasks, so trajectories need a
stronger model. Order is now 0 → 1 → 1.5 → 2 → 3.
- **Built (SIMS):**
  - `foundry/runner/openai-round.ts`: the harness's `modelRound` port for an OpenAI-compatible model. The harness still runs
    the loop (tools, approvals, `tool_search`, nudges); only each model round goes to Bitdeer. It sends the harness's
    structured history (`toolHistory`) and the tools as the harness renders them (`renderedTools`), streams thinking
    and text back, and reports the round's token counts as its stats. Retries 429/5xx/network twice; any failure to
    get an answer is an infra reason. The key goes only to `api-inference.bitdeer.ai`.
  - `config/runner.json` (loaded by `foundry/runner/models.ts`): which model runs (`"model": "local"` or a remote entry),
    and per remote model the provider id, the student it stands in for, the simulated window (`ctxSize`), how to turn
    thinking off, a per-attempt budget (requests, tokens). `MODEL=<name>` overrides it for one run. See
    `config/README.md`.
  - a per-attempt record of every model request and answer, usage and timing (since Phase 2.3, the event log's
    `model` lines) and a model report;
    `label()` counts model infra reasons (remote side).
  - Experiment 02 runs whichever model `config/runner.json` names.
- **Built (harness, branch `sims-research` on tetherto/qvac-harness, pushed and merged with main on 2026-12-09;
  SIMS points at it):** opt-in `modelRoundSummary`. With it, a remote run
  folds its own rounds when the last round's token reading passes the student window's trigger (75–95% by window
  size), and the remote model writes the summary. Same fold code as a local run. ADR
  `docs/decisions/2026-12-05-the-owner-folds-a-remote-runs-rounds.md`.
- **Findings:**
  - A run with a port loads no local model (41 ms spike); `agent.ctxSize` sets the window, so no model lookup either.
  - Bitdeer reports prompt, output, thinking and cached tokens on every streamed answer. The window reading is
    prompt + output − thinking: what the next request carries. Never estimated from characters (harness rule).
  - GLM-5.3 on Bitdeer cannot turn thinking off (every switch tried is ignored or rejected), so the harness's
    "no thinking" rounds still think; a `predict` cap gets room added for it.
  - First run (todo/001, GLM-5.3, 32K): solved the task's intent in 4 requests, 15 s, but **FAIL**: it also
    completed task 8 (due "today"). The harness stamps the user turn with the machine's date (12-05) while the env's
    `today` is 12-03; the model noticed the mismatch. Fixed 2026-12-06: the run clock is frozen at the env's date
    (`foundry/runner/clock.ts`); rerun PASS on GLM-5.3 and GLM-5.3-Flash.
  - Live fold check (GLM-5.3 at a 4K window, scratch script): folded at round 5 (3,576 → 2,240 tokens), and the
    answer needed a fact only the summary still carried: correct.
  - On real task work (todo/002, a long test task, GLM-5.3 at 16K, two runs): 2 summaries per run, and the
    summaries kept the facts the task needed. Both runs FAIL on the harness's 10 tool rounds. todo/002 was deleted
    on 2026-12-09, with everything it added (notes04 §8).
- **Done when:** a task runs end to end on GLM-5.3 ✅; a long run summarises at the student window ✅ (todo/002,
  since deleted); the harness change is on a pushed branch and SIMS uses it ✅.
- **Left for later, not blocking:** opening a PR from `sims-research` to Tether's main; the exact remote model
  names (each gets a tool-call and thinking-switch check) and the window per student (Phase 4).

### Phase 2: Trajectories and verifier gates ✅ done (built and closed 2026-12-09)
Planned in detail in `docs/implementation/phase-2.md` (sub-phases 2.0–2.8), deleted when the phase closed; it is in
git history. What it built:
- **Foundry**, in two parts:
  - **control** (Python, `src/foundry/`, `uv run foundry`) holds the secrets, checks health, resets, reads the
    world's date, verifies and labels;
  - the **runner** (TypeScript, `foundry/runner/`, formerly `runner-ts/`) runs the harness loop for one attempt
    from a `spec.json` and never sees the control token.
  - The runner reaches the harness by relative path, not an `@qvac/harness` link. `scripts/setup-harness.sh` sets
    up a fresh clone; `CLAUDE.md` links to the harness's own rules and skills.
- **The task format:** `tasks/<env>/<id>/task.yaml` (prompt, doors, tool allowlist, run settings), `task.md`,
  `verifier.py`, `gates.json`. A Python-only loader with a strict schema. The task hash covers `task.yaml` and
  `verifier.py`, and there is no hand-kept version field. `gates.json` replaced the planned `golden/` and
  `near_miss/` folders.
- **One command:** `uv run foundry run <task> [--model] [--timeout] [--host]`, replacing the planned
  `sims.run_task`. Experiment 02 is deleted.
- **The event log:** one `runs/<id>/events.jsonl` per attempt, raw and in order, from five sources (control, runner,
  harness, model, mcp). It is never rewritten, and changes only add fields or kinds. It replaced the planned
  "trajectory JSON format" and the old `model.jsonl` and `wire.jsonl`. `attempt.json` is a summary built from it,
  and the line format is `foundry/schema/events.v1.schema.json`.
- **Runner guards:** the task's tool allowlist is checked on every model request (any other tool, `exec` included,
  is INFRA). Harness errors are INFRA except a reached budget or a context overflow. Every approval is recorded.
  The harness version is recorded and warned about when dirty or off the pin, never refused.
- **The runner in a container**, on an agent network where the only app service is MCP. Its image tag is the
  harness commit plus a hash of the runner code. `--host` keeps the node path for local models (Docker on macOS
  has no GPU).
- **A model proxy**, one per attempt, holds the Bitdeer key, so the runner holds no secret. The internet stays
  open, so web tools can come later.
- **The terminal reader:** `uv run foundry show <attempt|latest> [--raw] [--thinking] [--setup]`, built over the
  event log alone.
- **Done when:** one trajectory can be read end to end ✅; the gate tests pass for each task ✅; you've signed off on
  the todo/001 verifier ✅ (2026-12-09); an attempt runs with the runner in a container, holding no control token ✅.
- **Carried forward:**
  - close the runner's way to the Mac's published ports (`host.docker.internal`) before the first terminal task
    (Phase 5);
  - live web or a frozen copy, decided when a task type needs web tools (Later);
  - the platform line: research what the harness's `platform` setting controls before Phase 3 collects training
    data (Phase 3);
  - an HTML reader in a Foundry UI (Phase 3's hand review is its first user); moved to Phase 2.5 (deferred).

### Phase 2.5: Foundry UI ⏸ (deferred 2026-12-09)
Deferred by you on 2026-12-09: we stay with the CLI for now. The plan below and its zoomed-in version are kept;
nothing of it is built.
Moved ahead of Phase 3, as 1.5 was: until now Foundry works only in a terminal, and Phase 3's 200 attempts and
hand review need a better way to read them. Zoomed in: `docs/implementation/phase-2.5.md` (sub-phases 2.5.1–2.5.6).
- **Builds:**
  - `uv run foundry ui`: a local web app. A FastAPI server in Foundry control (`src/foundry/ui/`) and a React + TS +
    Vite + Tailwind frontend (`foundry/ui/`), the envs' stack.
  - An attempt list, with filters, and a reader over the same steps as `foundry show` (`src/foundry/trajectory.py`):
    one parser, two ways to look at it.
  - A live view of an attempt while it runs.
  - Starting runs from the UI: it runs `foundry run` as a child process, so labels and files are the same.
  - Hand-review notes per attempt (`runs/<id>/review.json`), also printed by `foundry show`.
- **Done when:** you read a finished attempt in the UI with nothing missing next to `foundry show`; you watch,
  live, a run you started from the UI; you save hand reviews; all tests pass.
- **Not in it:** batch views and pass rates (Phase 3), stopping a run, several runs at once.

### Phase 3: Batches ⬜
Zoomed in: `docs/implementation/phase-3.md` (sub-phases 3.0–3.9; draft, decisions D1–D15 open).
- **Builds:**
  - An orchestrator running N tasks × K attempts, one Compose project per attempt, in parallel with separate ports.
  - A result index and pass rates.
  - 15–20 hand-written tasks on the to-do app and a second app.
  - Faster resets (a template database) if needed.
  - One stack per attempt also settles two runner rules carried over from the removed hardening sheet: no two
    attempts share an env or an MCP session; and once runs get a time limit, a cancelled run is stopped before
    verify so a late write cannot land in the next attempt.
  - Before training data is collected: the platform line. The harness writes "You run on <OS>." into the system
    prompt, and the same `platform` setting decides which skills are offered and how some tools behave. In the
    container it says Linux. Research what it controls, then decide what training runs present (carried from
    Phase 2).
  - Pass rates per task × model, in the terminal; the hand review below reads attempts with `foundry show`.
  - Optional, for date variety in training data: seed dates stored as offsets from "today", and `SIMS_TODAY` picked
    per attempt. The runner already stamps each run with the env's date (`foundry/runner/clock.ts`) and verifiers work from
    `world.today`, so only the seed changes.
- **Done when:** 200 attempts complete, pass rates exist per task, and 20 trajectories have been read by hand.

### Phase 4: Teacher shaped for the student ⬜
The connector and the remote fold moved to Phase 1.5. What is left:
- **Builds:**
  - Token counts in the student's tokenizer (today the window is read in the teacher's tokens).
  - Fuller student profiles (tokenizer, reasoning cap, tool-result caps) beyond the window in `foundry/runner/models.ts`.
  - A spending cap across a batch (Phase 1.5 caps one attempt).
- **Done when:** the Phase 3 tasks run with the teacher through the harness, shaped for the student, and recorded with their profile.
- **You decide:** the spending cap, the student models and windows; you check GLM/Bitdeer terms for training on outputs.

### Phase 5: More apps and a task factory ⬜
- **Builds:**
  - CRM, email and calendar apps from the template.
  - An office/files environment that uses qvac-harness's built-in file and office tools.
  - **Before the first terminal (`exec`) task:** close the runner's way to the Mac's published ports. Today the
    runner container reaches them through `host.docker.internal`, and the backend API takes no token (carried from
    Phase 2). The container already has an empty `/workspace` for file and office tasks.
  - Multi-app tasks.
  - A **task factory:** a strong coding model writes new tasks, verifiers and near misses, filtered automatically by the gates.
- **Done when:** generated tasks pass the gates, and a hand review of 20 shows what share are actually good.
- **You own:** the gate rules and the hand review.

### Phase 6: Environment factory ⬜
- **Builds:** spec → a coding agent builds the app, MCP server, seed data and tasks on the template → gates.
- **Done when:** one new environment has been built from a spec alone, with tasks that pass the gates.

### Phase 7: Distillation (training and evaluation) ⬜
- **Builds:**
  - SFT data exported from the event logs (`runs/<id>/events.jsonl`), one example per model request with loss on assistant turns only. It includes fold summaries, recovery turns and the data-mix rules (notes01 §9).
  - De-duplication; held-out environments.
  - Fine-tune the student, convert to GGUF, **evaluate inside qvac-harness locally**, alongside qvac's benchmarks (BFCL, τ²-bench, Terminal-Bench).
- **Done when:** a fine-tuned student does measurably better than the base model on held-out environments, beyond run-to-run noise (at least 3 seeds).
- **You own:** the evaluation (held-out set, metrics, confidence intervals).

### Phase 8: Close the loop ⬜
- **Builds:**
  - The student generates its own trajectories (self-hosted model behind a tool-calling endpoint, e.g. vLLM).
  - On-policy RL on the environments (verl multi-turn or prime-rl).
  - Repeated rounds.
- **Done when:** the student improves over several rounds without new teacher data: the paper's self-improvement loop, for agents.

### Later ⬜
- **Browser-as-text door:** a browser MCP on the same apps.
- **Screen door:** screenshots and clicks; needs a vision student and a qvac-harness plugin.
- Real off-the-shelf software as environments, in Compose with its own services.
- **Web tools** (`web_search`, `web_fetch`): the runner's network reaches the internet, but live results change
  from day to day. Decide, when a task type needs them, whether training tasks use the live web or a frozen copy
  (carried from Phase 2).

---

## Change log

| Date | Change |
|---|---|
| 2026-12-03 | First interim version, from the discussions in `notes01.md` and `notes02.md` |
| 2026-12-03 | Phase 1 built. MCP door via a runner bridge (the harness refuses localhost MCP). Deferred tools vs `defer: false` finding. See `notes03.md` |
| 2026-12-03 | Shared verifier structure (`src/sims/verify`, seed snapshot at reset, `gates.json` + generic gate test); two new principles. See `notes03.md` §10 |
| 2026-12-09 | Phases 1 and 1.5 closed by you: the task solved live, the teacher called through the harness, summaries working. The harness change lives on the pushed branch `sims-research`; a PR to Tether's main is left for later. Next: Phase 2 |
| 2026-12-09 | todo/002 deleted, with everything it added (seed rows 101–130, `get_task`, note previews, the UI clamp, `glm-5.3-16k`, the bigger budget, the `TASK` switch and summary recording in experiment 02). It had shown summaries working on real work. Next: Phase 2 |
| 2026-12-06 | todo/002 added: a long task (30 Work tasks with long notes) sized past a 32K window, so a run must summarise. New MCP tool `get_task`; note previews in `list_tasks`; `glm-5.3-16k` entry; budget 150 requests / 4M tokens |
| 2026-12-06 | One clock per attempt: the harness is stamped with the env's `today`, not the machine's. Phase 3 gains the optional relative-dates item |
| 2026-12-09 | Phase 2 started: zoomed-in plan in `docs/implementation/phase-2.md` (Foundry control + runner, one event log per attempt, runner in a container, terminal reader) |
| 2026-12-09 | `docs/04-bridge-hardening.md` removed. Its open items moved here (Phase 2: approvals, `exec` check, local-model INFRA; Phase 3: one stack per attempt, cancel before verify). References to it in code and docs reworded |
| 2026-12-09 | Phase 2 closed by you: the todo/001 verifier signed off, the reader checked by reading trajectories. Built: Foundry (control + runner), `task.yaml`, `foundry run`, the event log, runner guards, the runner container and model proxy, `foundry show`. Carried forward: host gateway (Phase 5), platform line and HTML reader (Phase 3), live or frozen web (Later). `docs/implementation/phase-2.md` deleted. Next: Phase 3 |
| 2026-12-09 | Phase 2.5 added ahead of Phase 3: the Foundry UI (attempt list, reader, live view, runs from the UI, hand reviews), FastAPI + React/Vite. Phase 3's HTML-reader item moved into it. Zoomed-in plan in `docs/implementation/phase-2.5.md` |
| 2026-12-09 | Phase 2.5 deferred: stay with the CLI. 2.5.1's code removed; its plan kept. Phase 3's pass rates are in the terminal and its hand review uses `foundry show`. Next: Phase 3 |
| 2026-12-09 | Phase 3 zoomed in (draft for review): `docs/implementation/phase-3.md`. Platform research first; then stacks, batches and the report; then ~17 new tasks on the to-do app and a second app; then the 200-attempt batch and hand review. Decisions D1–D15 open |
| 2026-12-05 | Phase 1.5 added (teacher through the harness, moved ahead of Phase 2) and built: Bitdeer connector, model log, remote fold as an opt-in harness branch. Phase 4 reduced to what is left |
