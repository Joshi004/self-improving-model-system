# Phase 2 implementation: Foundry, the event log and the runner container

**What this is:** the zoomed-in plan for Phase 2 of `docs/03-trajectory-framework-plan.md`, split into sub-phases
(2.0 to 2.8) that are built and closed one after another.

**Lifetime:** temporary. When every sub-phase is closed, the lasting facts move into `docs/00-project-overview.md`
and `docs/03-trajectory-framework-plan.md` (sub-phase 2.8), and this file is deleted. Nothing else should link to
it for the long term.

**Started:** 2026-12-09. Background: the Phase 2 discussion of 2026-12-09 (log design, Foundry, containers, doors).

---

## How to use this document

**For you:** read *Where we end up* for the picture, then the status table. Each sub-phase says what gets built,
why, and the check that closes it. Since 2026-12-09, Claude closes a sub-phase once its check passes; verifier
sign-off and gate rules stay yours.

**For Claude:**
- Work on one sub-phase at a time, in order, unless the owner says otherwise. Do not start the next one before the
  current one's check passes and it is closed. Close it yourself when the check passes, but stop for the owner on
  *Decide first* items and on verifier sign-off.
- Before starting a sub-phase, re-read it here and settle its *Decide first* items with the owner.
- When a sub-phase closes, update its status in the table and in its heading, and write the outcome in its
  *Result* line (what was built, what changed from the plan). Record changes of plan in the change log at the end.
- Working style is build-and-explain (`docs/02-learning-mode-agreement.md`). The owner owns verifiers and gate rules.
- Git is read-only (`CLAUDE.md`): leave changes in the working tree and list the changed files.

Status marks: ⬜ not started · 🔄 in progress · ✅ closed · ⏸ on hold

---

## Status

| Sub-phase | What | Status |
|---|---|---|
| 2.0 | Layout: `runner-ts` becomes Foundry; setup script; CLAUDE.md links | ✅ |
| 2.1 | Task format: `task.yaml`, loader, tool allowlist | ✅ |
| 2.2 | Split control and runner; `uv run foundry run <task>` | ✅ |
| 2.3 | The event log: one `events.jsonl` per attempt | ✅ |
| 2.4 | Runner guards: tool allowlist, local-model INFRA, harness version check | ✅ |
| 2.5 | The runner in a container, on its own network | ✅ |
| 2.6 | Model proxy: the runner holds no key | ✅ |
| 2.7 | Terminal reader: `uv run foundry show <attempt>` | ⬜ |
| 2.8 | Close Phase 2: verifier sign-off, docs, delete this file | ⬜ |

**Phase 2 is done when** (from docs/03, plus what this plan adds):
- one trajectory can be read end to end in the terminal reader;
- the gate tests pass for each task;
- you have signed off on the todo/001 verifier;
- an attempt runs with the runner in a container, holding no control token.

---

## Where we end up

**Foundry** is the application that runs attempts and records them. It has two parts:

- **Foundry control** (Python, `uv run foundry ...`): runs on the host. Holds the secrets (control token, model API
  key). Checks the app is healthy, resets it, starts the runner, verifies the result, labels the attempt, writes the
  log's opening and closing lines. Later (Phase 3) it runs batches, and later still it gets a UI.
- **Foundry runner** (TypeScript, `foundry/runner/`, formerly `runner-ts/`): runs the qvac-harness loop for one attempt and nothing else.
  It gets a spec file (prompt, date, model, tools), writes its part of the log, and exits. It never sees the control
  token. From 2.5 on it runs in its own container.

One attempt, at the end of Phase 2:

```
Foundry control (host)                          Docker
  1. health, reset (token) ───────────────────►  app stack: frontend, backend, db, mcp, control
  2. read the world's date (GET /meta/today)
  3. write runs/<id>/spec.json and the
     log's opening lines
  4. start the runner container ──────────────►  runner (harness + model loop)
                                                   ├─► mcp           (agent network: the only app door)
                                                   └─► model proxy ─► model API (Bitdeer)   (2.6)
                                                   writes runs/<id>/events.jsonl (mounted folder)
  5. wait for it to exit
  6. verify (token) ──────────────────────────►  control
  7. write verdict and label into the log;
     write attempt.json (a summary)
```

Why it is shaped like this:
- **A tool acts where its code runs.** MCP tools act inside the app. But the harness's own tools (terminal `exec`,
  files, office) act on the machine the harness runs on. Running the runner in a container means that machine is a
  throwaway Linux container, not your Mac. Phase 2 offers only MCP tools; the container is built now so the other
  doors can be added later without rework.
- **The runner holds no secrets.** Reset and verify need the control token, so they live in control. Since 2.6 the
  model key is held by a model proxy, one per attempt, and not by the runner. The runner's network keeps its way
  out to the internet (owner, 2026-12-09), so web tools can come later without rework.
- **Everything is recorded once, raw, and converted later.** The event log is the single source of truth. The
  trajectory you read, training examples (Phase 7), and statistics are all converters over it.
- **Portable.** Control is Python with uv; the runner is a container image. The same files run on a Linux server.

Out of scope for Phase 2 (where they go instead):
- one fresh app stack per attempt, parallel attempts, a cancelled run stopped before verify → Phase 3;
- the HTML reader inside a Foundry UI → after Phase 2 (Phase 3 hand review is the first user);
- browser door (UI clicks), terminal (`exec`) tasks, office tasks → the phases that add those task types (Phase 5 or
  a new phase); the container and networks from 2.5 are built to take them. **Before the first terminal task**, the
  runner's way to the host gateway (the app's published ports, 2.5 and 2.6) must be closed;
- web tools (`web_search`, `web_fetch`) → when a task type needs them; the internet is open, but live results
  change from day to day, so whether training tasks use the live web or a frozen copy is decided then;
- the platform line (see *Open research*).

---

## 2.0 Layout: Foundry ✅

**Goal:** the code has the shape and names of the application before we add to it.

**Builds:**
- Move `runner-ts/` to `foundry/runner/` (tests to `foundry/runner/test/`). Fix imports, the test command, and every
  doc that names `runner-ts`.
- A Python package `foundry` (`src/foundry/`) with a CLI entry: `uv run foundry --help`. Empty commands for now.
- `src/sims/` stays: it holds the shared verifier library (`sims.verify`), which the env's control container mounts
  at `/srv/sims/verify`, and `sims.check` / model access. No change to the env containers.
- `scripts/setup-harness.sh`: on a fresh clone, init the submodule, check Node (`.nvmrc`) and Bun versions, install
  the harness's dependencies, run the runner tests.
- `CLAUDE.md`: a short section pointing to the harness's own skills and rules (`vendor/qvac-harness/CLAUDE.md`,
  `vendor/qvac-harness/.claude/skills/`) and to this file while Phase 2 is open.
- Experiment 02 keeps working (it imports from the new path) until 2.2 replaces it.

**Decide first:** the folder names (`foundry/runner/` and `src/foundry/`) are a proposal.

**Check:** `node --test foundry/runner/test/*.test.ts`, `uv run pytest`, and one experiment 02 run on
`glm-5.3-flash` all pass; `grep -r runner-ts` finds nothing outside the change log.

**Result:** closed 2026-12-09. Built as planned: `foundry/runner/` (52 tests pass), `src/foundry/` with
`uv run foundry` (`run` and `show` are placeholders until 2.2 and 2.7), `scripts/setup-harness.sh` (inits the
submodule only on a fresh clone and warns, never moves, when the checkout is off the pin or dirty; checks Node and
Bun, installs nothing itself), and a `CLAUDE.md` layout list plus a section on the harness's own `CLAUDE.md` and
skills. Experiment 02 PASSed on `glm-5.3-flash` from the new paths with the same `toolsHash` as before the move.
Changes from the plan: the folder names were kept as proposed; the runner still reaches the harness by relative
path (`../../vendor/qvac-harness/...`), not an `@qvac/harness` package link; the CLI uses argparse; `notes/` keeps
its dated mentions of `runner-ts`, so the grep check excludes it. Noticed: plain `uv run pytest` also collects the
harness's `bench` tests (20 skips); not changed here.

---

## 2.1 Task format ✅

**Goal:** a task is data. The runner can run any task without code changes.

**Builds:**
- `tasks/<env>/<id>/task.yaml`, read by Foundry control (Python). Fields:

  ```yaml
  id: todo/001
  env: todo
  prompt: Mark every overdue task in my Home list as done.
  doors: [mcp]                    # how the model may act: mcp now; browser, exec, files later
  tools:                          # allowlist: the only tools the model may be offered (2.4 enforces)
    - todo__list_tasks
    - todo__complete_task
    - todo__create_task
    - todo__update_task
    - todo__delete_task
  run:
    defer: true                   # McpPlugin's deferred tools (deployment default)
    max_tool_rounds: 10           # the harness default; long tasks may raise it
  tags: [dates, filtering, traps]
  ```

  `tool_search` and other tools the harness adds itself are allowed by the runner, not listed per task.
- The folder keeps `task.md` (for people: intent, traps, answer key), `verifier.py`, `gates.json`. The old plan's
  `golden/` and `near_miss/` folders are not needed: `gates.json` already holds the correct and near-miss cases.
- A loader in Python only (`src/foundry/task.py`), with a schema check that rejects unknown or missing fields. The
  runner never reads `task.yaml`: from 2.2 it gets the task's fields through `spec.json`.
- A **task hash**: sha256 over `task.yaml` and `verifier.py`, the files that change what the model sees or how it
  is judged, recorded with every attempt (2.3), so a trajectory says exactly which version of the task it ran.
  There is no hand-kept `version` field.
- Move todo/001 onto it; `task.md` loses its "The full task format comes in Phase 2" line.
- The gate test also checks that every task folder has a valid `task.yaml`.

**Decide first:** settled with you on 2026-12-09: the field list without `version`; the hash alone, over
`task.yaml` and `verifier.py`; the loader in Python only.

**Check:** `uv run pytest tests/test_task_format.py tests/test_task_gates.py` passes.

**Result:** closed 2026-12-09. Built: `tasks/todo/001/task.yaml`; `src/foundry/task.py` (`load_task`,
`task_hash`, `task_dirs`; PyYAML added); `tests/test_task_format.py` (todo/001 loads, 26 refusal cases
with the field named, the hash follows only `task.yaml` and `verifier.py`); `tests/test_task_gates.py` checks that
every task folder is complete, without needing the stack. todo/001's hash: `sha256:a569164…`. Changes from the plan:
the loader is Python only, there is no `version` field, and the hash covers two files rather than the whole folder.
All fields are required; the only door accepted is `mcp`; `tool_search` may not be listed. Experiment 02 still
carries its own prompt until 2.2 deletes it.

---

## 2.2 Split control and runner; `foundry run` ✅

**Goal:** one command runs any task. Control does everything that needs the token; the runner only runs the model.

**Builds:**
- `uv run foundry run todo/001 [--model glm-5.3]`. Control:
  1. loads `task.yaml` and `config/runner.json`;
  2. checks the env's stack is up (`/health`), resets it (`/reset`), reads the world's date (`GET /meta/today`);
  3. makes the attempt id `<UTC time>_<env>-<id>_<6 random hex>` (the random part is for Phase 3's parallel runs);
  4. writes `runs/<id>/spec.json`: task id and hash, prompt, date, model choice, MCP URL, tool allowlist, run
     settings. No secrets in it;
  5. starts the runner (on the host with `node` in this sub-phase; in a container from 2.5) and waits;
  6. checks health again, calls `/verify`, and decides the label (PASS / FAIL / INFRA) from health, the runner's
     report and the verdict;
  7. writes `runs/<id>/attempt.json` and exits 0 / 2 / 3 as today.
- The runner (`foundry/runner/run.ts`): reads `spec.json`, freezes the harness clock at the given date, builds the
  bridge tools, runs the harness, writes its logs, and writes a report of its own infra reasons. It no longer calls
  the control door: `control.ts`'s reset and verify move to Python.
- The labelling logic in `infra.ts` moves to Python (control decides the label); its tests move with it.
- The model key still reaches the runner as an environment variable until 2.6.
- Experiment 02 is deleted; `docs/00` §5 ("experiment vs task") is rewritten for the new command.

**Decide first:** nothing new; the shape was agreed on 2026-12-09.

**Check:**
- `uv run foundry run todo/001` gives PASS on `glm-5.3-flash`, as experiment 02 did, with the same `toolsHash`;
- a test that the runner's environment and `spec.json` carry no control token;
- stopping the app stack before a run gives INFRA, not FAIL.

**Result:** closed 2026-12-09. Built: control in `src/foundry/` (`control.py`: the env's doors over httpx,
ports and token from `envs/<env>/.env`; `models.py`: picks the `config/runner.json` entry; `label.py`: the label
rules from `infra.ts`; `attempt.py`: one attempt; `cli.py`: `foundry run <task> [--model] [--timeout]`). The
runner's entry is `foundry/runner/run.ts`, reading `spec.json` through `spec.ts`; it writes `runner-report.json`
(its infra reasons, the bridge and model reports, `toolsHash`) and exits 0, and control labels. Deleted:
`experiments/02-todo-mcp.ts`, `foundry/runner/control.ts`, `infra.ts` (tests moved to `tests/test_label.py`),
`dotenv.ts`. Docs: `docs/00` §2–5, §10, §12, §13, `config/README.md`, `envs/todo/README.md`. Check: PASS on
`glm-5.3-flash` (`2026-12-09T11-38-14Z_todo-001_3b465d`), `toolsHash` `sha256:4b9100c3…` equal to experiment 02's
last run; `tests/test_foundry_run.py` shows the runner's environment and `spec.json` carry no token (and the token
is in no file of the real attempt); with the stack stopped: INFRA, exit 3, runner not started. 103 Python tests,
51 runner tests. Changes from the plan: control resolves the model entry and puts it in `spec.json`, so the runner
never reads `config/`; the runner's environment is built from nothing (`PATH`, `HOME`, `TMPDIR`, `LANG`, `TERM`,
`QVAC_*`, and the Bitdeer key for a remote model); a `--timeout` (default 1800 s) stops a hung runner (INFRA);
control refuses to start (exit 1) when `node` is not the `.nvmrc` version; the bridge expects as many tools as the
task lists (comparing names stays in 2.4); `task.yaml`'s `max_tool_rounds` now reaches the harness
(`maxToolRounds`).

---

## 2.3 The event log ✅

**Goal:** one file per attempt records everything that happened, raw, in order. Every later format (the trajectory
you read, training data, statistics) is built from it, and an old log stays readable when formats change.

**Builds:**
- `runs/<id>/events.jsonl`, one JSON object per line, appended as things happen (a crash keeps everything up to
  the crash). Every line has:

  | Field | Meaning |
  |---|---|
  | `v` | the log format version (starts at 1) |
  | `seq` | one counter across the whole attempt, so order is exact across sources |
  | `t` | time (ISO, UTC) |
  | `source` | who saw it: `control`, `runner`, `harness`, `model`, `mcp` |
  | `kind` | what it is (below) |

- What each source records:

  | Source | Kinds |
  |---|---|
  | `control` | `attempt-start` (the header: attempt id, task id + hash, env name + hash, SIMS commit + dirty, harness commit + dirty, runner image tag from 2.5, model choice and student profile, the date, the prompt, doors and allowlist), `health`, `reset`, `runner-start`, `runner-exit`, `verify` (full verdict), `label` |
  | `runner` | `tools` (the definitions the model was offered, as rendered, with their hash), `approval` (tool, arguments, decision, who decided: today always the runner's auto-yes; closes old item R1), `report` (the runner's infra reasons), `error` |
  | `harness` | every completion event as the harness emits it: tool calls, tool results (as the model saw them, plus untrimmed when they differ), fold summaries, metrics, errors, run start and end. Consecutive text or thinking pieces of one round are joined into one line (start and end times kept); nothing else is changed |
  | `model` | each remote model request and answer, exactly as sent and received (what `model.jsonl` holds today) |
  | `mcp` | each HTTP exchange with the MCP server (what `wire.jsonl` holds today) |

- Two writers, never at the same time: control writes the opening lines, then the runner appends (it gets the next
  `seq` in `spec.json`), then control appends the closing lines after the runner exits.
- **Rules:** a log is never rewritten. Changes only add fields or kinds. A change that breaks readers raises `v`,
  and readers keep reading the old version.
- `model.jsonl` and `wire.jsonl` stop being written; their content is in the event log. `attempt.json` stays as a
  short summary, and can be rebuilt from the log.
- **Local runs:** check whether the harness's `captureInferenceCalls` option gives each request the local model is
  sent, as an `inference-call` event. If it does, record it, and local runs carry their exact requests too. If not,
  record what exists and note the gap.
- A schema file for the line format, and a test that checks a real log against it.

**Decide first:** settled with you on 2026-12-09: `model.jsonl`, `wire.jsonl` and `runner-report.json` are replaced
by the event log; `captureInferenceCalls` is on for local and remote runs; control reads the runner's report from
the log, and `attempt.json` becomes a short summary built from it.

**Check:**
- a run on `glm-5.3-flash` produces a log that validates, with every model request, tool call, approval, MCP
  exchange and the verdict in it;
- a test rebuilds the list of model requests from the log and compares them with what was sent;
- one local Qwen run, to see what the local path records.

**Result:** closed 2026-12-09 by Claude (check passed). Built:
- Runner: `foundry/runner/events.ts` (the log writer, text joining); `foundry/runner/attempt.ts` (the attempt's
  body, importable, so the end-to-end test can point it at a fake model); `run.ts` is the command around it.
  `spec.json` is version 2 with `log.nextSeq`. Deleted: `wire.ts`, `provenance.ts` and their tests.
- Control: `src/foundry/events.py` (writer, resume after the runner, reader, `validate`, `runner_report`,
  `summary`; `uv run python -m foundry.events runs/<id>` checks one log); `src/foundry/provenance.py` (SIMS and
  harness commits, the env hash); `attempt.py` writes a line at each step and `attempt.json` from the log.
- Schema: `foundry/schema/events.v1.schema.json`.
- Tests: `foundry/runner/test/events.test.ts` and `attempt.test.ts`, in which the model requests rebuilt from the
  log equal the ones the fake server received; `tests/test_event_log.py` with one real log as a fixture
  (`tests/fixtures/events/todo-001-glm-5.3-flash/`). 55 runner tests, 240 Python tests.

Check:
- PASS on `glm-5.3-flash` (`2026-12-09T11-59-29Z_todo-001_b989e5`), `toolsHash` `sha256:4b9100c3…` as in 2.2. The
  log has 53 lines and about 100 KB, and validates. It holds the system prompt (in `inference-call`), 4 model
  requests, 3 approvals, 9 MCP exchanges and the verdict.
- With the stack stopped: INFRA, exit 3, and a valid 3-line log (header, health, label).
- Local Qwen (`--model local`, `2026-12-09T12-00-16Z_todo-001_343867`): FAIL. The model listed the tasks, then
  asked instead of acting. Its log validates.
  - What a local run records: per round, `inference-call` (the messages, tools and sampler settings, and the cache
    prefix key) and `inference-sent` (prompt, generated and cached tokens, time to first token, outcome).
  - The gap: the prompt text after the chat template is applied (what the engine tokenises) is not recorded,
    and `sentMessages` is absent for this model. Remote runs get `inference-call` but no `inference-sent`; their
    tokens are in the `model` lines.

Changes from the plan:
- The world's date has its own `today` line, after the header.
- Each line's content sits under `data`.
- `runner-report.json` is gone: the runner's report is its last log line.
- `attempt.json` is a short summary built by `summary()` from the log. It drops the bridge and model reports and
  the tool definitions, which are in the log.
- `jsonschema` is a main dependency, not dev only, because `python -m foundry.events` uses it.
- The runner no longer reads git: control records the harness commit in the header.

---

## 2.4 Runner guards ✅

**Goal:** an attempt cannot silently run in a shape we did not intend. These are the open items carried over from
the removed hardening sheet (R3, R4), widened.

**Builds:**
- **Tool allowlist:** before the first model request, the runner compares the tools it is about to offer with the
  task's `tools` list (plus the harness's own `tool_search`). Any other tool, including `exec`, stops the attempt as
  INFRA with a clear reason. This replaces the narrower "no `exec`" check.
- **Local-model failures are INFRA:** a harness `error` event that is not the model's fault (load failure, engine
  crash) labels the attempt INFRA, as remote failures already do.
- **Harness version check:** control warns when the harness checkout has local changes or is not at the commit
  SIMS pins, and the log header records the commit, `dirty` and the pin. It never refuses and there is no `--dev`
  (owner, 2026-12-09: the harness changes often). A dirty or off-pin attempt is a development run.

**Decide first:** settled with you on 2026-12-09: the harness check warns and records instead of refusing; a harness
`error` event is INFRA except the remote budget being reached and a context overflow, which stay the model's (FAIL).

**Check:** tests for each guard: an extra tool refused, a fake engine error labelled INFRA, a dirty or off-pin
harness warned about and recorded.

**Result:** closed 2026-12-09 by Claude (check passed). Built:
- `foundry/runner/guards.ts`: `toolGuard` (the task's tools plus the harness's own `tool_search`; anything else,
  `exec` included, is named and refused) and `harnessErrorReason` (the label rule for harness `error` events).
- The tool allowlist is checked in three places:
  - the bridge, at setup: the env's tools must be the task's by name (`expectedTools` is now the list, not a
    count);
  - the remote model round port, before every request is sent: nothing reaches Bitdeer;
  - every `inference-call` event, which is the only place a local run shows its tools; a refusal stops the run.
    For a local run the request may already have gone out; the attempt is INFRA either way.
  A refusal is a `runner` / `error` line with stage `tool allowlist`, and an infra reason in the report.
- Every harness `error` event is an infra reason, except the budget text and the harness's
  `CONTEXT_OVERFLOW_MESSAGE`. The event carries only a message and a name, so the exceptions match on text.
- Control: `provenance.harness_pin()` (SIMS's submodule entry) and `harness_warnings()`; the header's `harness`
  gains `pinned` (in the schema, not required, so older logs stay valid).
- `runAttempt` takes an optional `harness` factory, so tests can play scripted harness events.
- Tests: `foundry/runner/test/guards.test.ts`; new cases in `bridge.test.ts` (an extra, a missing, a renamed tool)
  and `attempt.test.ts` (an `exec` in an inference call, an engine error, an overflow, the port refusing before
  sending, a reached budget staying FAIL); `tests/test_foundry_run.py` (clean, dirty, off-pin harness);
  `tests/test_event_log.py` (`pinned` in the header). 63 runner tests, 247 Python tests.

Check:
- PASS on `glm-5.3-flash` (`2026-12-09T12-15-57Z_todo-001_594285`), `toolsHash` `sha256:4b9100c3…` as before, no
  harness warning, `harness.pinned` in the header; every round offered only the task's tools and `tool_search`
  (round 1 only `tool_search`, the tools being deferred).
- Local Qwen (`2026-12-09T12-16-11Z_todo-001_617ae4`): FAIL with no infra reason (the model listed the tasks
  repeatedly and stopped); the guard did not refuse a legitimate local run.

Changes from the plan:
- The harness check warns and records; it does not refuse, and there is no `--dev`.
- The allowlist is checked on every request, not only the first, since `tool_search` changes the list round to
  round.
- The env's tools are compared with the task's at bridge setup too.

---

## 2.5 The runner in a container ✅

**Goal:** the runner runs in its own Linux container, which can reach only the app's MCP door (and the model API
until 2.6). Your Mac is no longer the machine the harness acts on.

**Builds:**
- `foundry/runner/Dockerfile`: Node 24.23 (`.nvmrc`) and Bun 1.4.4; the harness at the pinned commit; its
  dependencies installed **inside** the image (the Mac's `node_modules` cannot be copied: native modules differ per
  system; the harness ships Linux builds for x64 and arm64); the runner code.
- **Image tag** = harness commit + a hash of the runner code. Recorded in the log header.
- `foundry/runner/compose.yaml`: the runner service, merged with the app's own file
  (`docker compose -f envs/todo/compose.yaml -f foundry/runner/compose.yaml run --rm runner`), so the app files do
  not know about the runner.
- **Two networks:**
  - *agent* network: the runner and the MCP server only;
  - *app* network: frontend, backend, db, control, and the MCP server.
  The runner cannot reach the backend, the database or the control door. This needs the MCP service attached to
  both networks in `envs/todo/compose.yaml` and `envs/_template/compose.yaml`.
- Mounted into the runner: `runs/<id>/` (the log and spec, read-write) and an empty `/workspace` (unused in Phase 2;
  the place file and office tasks will work in later).
- `foundry run` starts the runner this way by default. `--host` runs it with `node` on the host, for local GGUF runs
  on the Mac (Docker on macOS has no GPU access).
- **Development:** ~~a compose option mounts the runner source over the image's copy~~. Dropped (owner,
  2026-12-09): `foundry run` builds the image when its tag is missing, so the tag always names the code that ran.
- `scripts/setup-harness.sh` gains the image build.

**Decide first:** nothing new; see *Open research* for the platform line, which this sub-phase changes.

**Note: the platform line changes here.** In the container the harness sees Linux, so the system prompt says "You
run on Linux." instead of "You run on macOS.", and anything else the harness decides by platform may change too.
Phase 2 does not change this setting; the log header records the platform and the full system prompt is in the log.
Until the research is done, treat container runs as development runs, not training data.

**Check:**
- `uv run foundry run todo/001` with the runner in the container gives PASS on `glm-5.3-flash`;
- the image tag is in the log header;
- from inside the runner container, the backend, the database and the control door cannot be reached (a test
  that tries and expects failure);
- the image builds from a clean clone with only `git`, `docker` and `uv` installed.

**Result:** closed 2026-12-09 by Claude (check passed). Built:
- `foundry/runner/Dockerfile` and `Dockerfile.dockerignore`:
  - Node 24.23.0 (bookworm-slim) with Bun 1.4.4 copied from `oven/bun`;
  - the harness's dependencies installed in the image with `bun install --frozen-lockfile`;
  - then the harness, `.nvmrc`, `config/runner.json` and the runner, tests included.
  The context is about 46 MB (allow-list ignore file); the image is 4.6 GB.
- `foundry/runner/compose.yaml`: the `runner` service (profile `runner`). It is on the agent network only, runs as
  control's uid:gid, has a read-only root with `/tmp` on tmpfs and `HOME=/tmp/home`, and mounts `runs/<id>/` at
  `/attempt` and `runs/<id>/workspace/` at `/workspace`. It uses no relative path: everything comes in
  `FOUNDRY_*` variables.
- `envs/todo/compose.yaml`, `envs/_template/compose.yaml`: networks `app` (every service) and `agent` (`mcp` only).
- `src/foundry/container.py`:
  - `image_tag`: `sims-foundry-runner:<harness commit 12>-<code hash 12>`, plus `-d<8>` over the harness's local
    changes when it is dirty;
  - `ensure_image`: builds when the tag is missing;
  - `preflight`: refuses, exit 1, when Docker does not answer or the env's mcp is not on its agent network;
  - `ContainerRunner`: `docker compose run`, the runner's variables passed by name only, and `docker rm -f` on a
    timeout or Ctrl-C;
  - `uv run foundry build`.
- Control:
  - the container is the default and `--host` keeps the node path; `--model local` without `--host` is refused;
  - the spec's MCP URL in a container is `http://mcp:8000/mcp` (`control.AGENT_MCP_URL`);
  - the header carries `image` and a new `imageId`; `runner-start` carries `how: container`, `image` and
    `container`; `attempt.json` gains `imageId` and `runner.how`;
  - `provenance.files_hash` now serves both the env hash and the image tag;
  - the schema only gains fields.
- `scripts/setup-harness.sh`: needs git, uv and Docker. It builds the image and runs the runner tests in it. Node
  and Bun only matter for `--host` and are warned about when missing.
- Tests:
  - `tests/test_runner_container.py`: the tag, the compose command and its environment, a timed-out container
    removed, the files' shape, the local-model refusal;
  - container cases in `tests/test_foundry_run.py`;
  - `tests/test_runner_isolation.py`: probes from a real runner container, skipped without Docker or the stack.
  Counts: 266 Python tests passed (20 skipped: the harness's bench); 63 runner tests on the Mac and in the image.

Check:
- PASS on `glm-5.3-flash` with the runner in the container (`2026-12-09T12-31-23Z_todo-001_c06e66`).
  - `toolsHash` `sha256:4b9100c3…` as before.
  - The header holds `image` `sims-foundry-runner:9f36786d0112-345ab81505bc` and its `imageId`.
  - `runner/start` says `linux`/`arm64`, and the system prompt says "You run on Linux.".
  - The attempt's files are the user's own, and the token is in none of them.
- From inside the runner container:
  - `mcp:8000` is open;
  - `backend`, `db`, `control` and `frontend` do not resolve (ENOTFOUND), and their app-network addresses do not
    answer;
  - `env` shows no control token.
- The image builds from a clean clone. The clone had these changes copied over, since they are not committed. The
  setup script ran with only git, Docker and uv on PATH and computed the same tag. A `--no-cache --pull` build took
  about 2 minutes, and the 63 runner tests passed in that image.
- Also checked:
  - `--host` still PASSes (`2026-12-09T12-31-42Z_todo-001_6bee8c`);
  - local Qwen with `--host` PASSed (`2026-12-09T12-32-06Z_todo-001_a963d3`);
  - `--timeout 3` gives INFRA, exit 3, a valid log, and no container left behind.
- **The host gateway is open, as expected until 2.6.** From the runner, `host.docker.internal` reaches all four
  published ports (3100 web, 8180 API, 8100 MCP, 9100 control). The bridge's gateway address refuses them. So the
  runner could call the backend API directly, which takes no token. The control door still needs the token. Phase
  2 offers only MCP tools, so the model has no way to make such a call.

Changes from the plan:
- No source mount for development: the image is rebuilt when its tag is missing.
- `--model local` without `--host` is refused.
- `uv run foundry build` was added.
- The image copies the harness working tree, not the pinned commit, and the tag says when it is dirty.
- The image also holds `config/runner.json`, because the runner tests read it.
- The platform is recorded in the runner's `start` line, not in the header.
- The container's time zone is UTC, so the date stamp reads `+00:00`; the date itself is unchanged.
- The image is 4.6 GB, not trimmed.

---

## 2.6 Model proxy ✅

**Goal:** the runner holds no secret. The model key sits in a small proxy instead, so a command the model may one
day run in the runner's container finds no key to read. The internet stays open (owner, 2026-12-09).

**Builds:**
- A model proxy (`foundry/runner/model-proxy.ts`, the `model-proxy` service in the runner's compose file, the same
  image). It holds the Bitdeer key, forwards `POST /v1/chat/completions` to Bitdeer only, and streams the answer
  back unchanged. The runner sends its model requests there without a key.
- One proxy per attempt, started by control before the runner and removed after it, however the runner ended. Only
  for a remote model in a container: `--host` runs keep the key on the host, and local models need no proxy.
- The model log is unchanged: the runner still records each request and answer as it sends and receives them.
- The agent network stays open to the internet.

**Decide first:** settled with you on 2026-12-09:
- do it in Phase 2;
- the key moves, and the internet stays open, so web tools can come later. The original goal of no internet is
  dropped;
- the host gateway stays open and is recorded. On Docker Desktop the runner reaches the Mac's published ports
  through `host.docker.internal`. With only MCP tools the model cannot use it; closing it is a must-fix before the
  first terminal task.

**Check:**
- a run still PASSes through the proxy;
- the runner's environment carries no model key, and the key is in no file of the attempt;
- the proxy is gone after a normal run and after a timeout;
- a test shows that the requests and answers logged through the proxy equal those sent directly;
- the host-gateway probe stays print-only.

**Result:** closed 2026-12-09 by Claude (check passed). Built:
- Runner:
  - `foundry/runner/bitdeer.ts`: `BITDEER_HOST`, `bitdeerEndpoint` (moved from `openai-round.ts`) and
    `proxyEndpoint`. It imports nothing from the harness, so the proxy does not load it.
  - `foundry/runner/model-proxy.ts`:
    - `startProxy({ upstream, port })`; as a command it reads the key with `bitdeerEndpoint`;
    - only `POST /v1/chat/completions` is forwarded, plus `GET /health`; everything else gets 404/405;
    - of the client's headers only `content-type` is passed on, and the key is added;
    - the answer streams through piece by piece, with Bitdeer's status, so 429/5xx keep their meaning for the
      runner's retries;
    - no upstream gives 502, and the runner leaving aborts the upstream request;
    - one log line per request (method, path, status, ms, bytes), never a body or the key.
  - `openai-round.ts` sends no `authorization` header when the endpoint has no key.
  - `spec.json` is version 3, with `modelUrl`: the proxy's URL, or null (host, local model).
  - `run.ts` picks the proxy when `modelUrl` is set.
- Control:
  - `attempt.py`: `proxy_name`, `proxy_url`, `model_keys`. `runner_env` gives the key only to a host runner, and
    `StartRunner` gains a `proxy` argument (the keys).
  - `runner-start` carries `proxy: {container}`; the schema only gains the field.
  - `container.py`: `ContainerRunner` starts the proxy (`docker compose run -d --no-deps --name
    foundry-proxy-<attempt> -e BITDEER_API_KEY … model-proxy`, values only in compose's environment) and waits up
    to 30 s for Docker's healthcheck. A failure is INFRA with the proxy's last output, and the runner is not
    started. The proxy is removed in a `finally`, after a normal exit, a timeout or Ctrl-C.
- `foundry/runner/compose.yaml`: the `model-proxy` service (agent network, read-only root, healthcheck), and a
  header saying why the network stays open.
- Tests:
  - `foundry/runner/test/model-proxy.test.ts` (8);
  - `attempt.test.ts`: an attempt sent directly and through the proxy logs equal requests and answers;
  - `spec.test.ts`, `openai-round.test.ts`;
  - `tests/test_runner_container.py`: the proxy's command and environment, unhealthy, never healthy, compose
    failure, removal after a timeout and Ctrl-C;
  - `tests/test_foundry_run.py`: `modelUrl`, keys to the proxy only, none for a local model;
  - `tests/test_runner_isolation.py`: no key in the runner, and a real proxy reached from a runner container
    (health 200, `/v1/models` 404, then removed).
  Counts: 74 runner tests (on the Mac and in the image); 277 Python tests passed, 20 skipped (the harness's
  bench).

Check:
- PASS on `glm-5.3-flash` through the proxy (`2026-12-09T12-55-05Z_todo-001_a1cd40`):
  - `toolsHash` `sha256:4b9100c3…` as before;
  - `modelUrl` `http://foundry-proxy-<attempt>:8080/v1`, and `runner-start` names the proxy;
  - the log validates (55 lines);
  - the key is in none of the attempt's files, and no runner or proxy container is left.
- `--host` PASSes (`2026-12-09T12-55-20Z_todo-001_6f91ae`, `modelUrl` null).
- `--timeout 3` gives INFRA with a valid log, and no container is left (`2026-12-09T12-55-27Z_todo-001_481ff3`).
- Local Qwen with `--host`: FAIL with no infra reason (`2026-12-09T12-55-38Z_todo-001_82b51a`). This is the 2B
  model, as in 2.4; the proxy path is not involved.
- The host gateway, printed: `host.docker.internal` reaches 3100, 8180, 8100 and 9100, and the bridge gateway
  refuses them, as in 2.5.

Changes from the plan:
- The internet stays open, and the host-gateway probe stays print-only (owner).
- One proxy per attempt, from the runner's image.
- `bitdeer.ts` split out of `openai-round.ts`.
- `spec.json` v3.

---

## 2.7 Terminal reader ⬜

**Goal:** you can read one attempt from start to finish, and see clearly what the log holds.

**Builds:**
- `uv run foundry show <attempt id | latest> [--raw] [--thinking]`, built over the event log only.
- What it prints, in order:
  1. a header: task, model and window, date, harness and image versions, label;
  2. the prompt as the model saw it (with the date stamp);
  3. numbered steps, each marked with its source and time: model turns (text; thinking folded unless
     `--thinking`), tool calls, approvals, tool results, summaries, errors, with tokens per model turn;
  4. the final answer;
  5. the verdict: reasons and warnings, then the label.
- `--raw` prints the log line(s) under each step, so you can see exactly what was recorded.
- Readable without colour (for logs and pipes) and with colour in a terminal.

**Check:** you read one todo/001 trajectory end to end and can say what happened at each step without opening the
raw files. This is docs/03's done-when for Phase 2.

**Result:** —

---

## 2.8 Close Phase 2 ⬜

**Builds:**
- **Verifier sign-off:** you review `tasks/todo/001/verifier.py`; its "DRAFT for the owner's review" note is
  replaced by your sign-off and the date.
- `docs/00-project-overview.md`: how to run an attempt and read it, the event log, Foundry's two parts.
- `docs/03-trajectory-framework-plan.md`: Phase 2 marked done with what was built and what changed; anything
  carried forward added to the later phases. From 2.6, this includes:
  - closing the runner's way to the host gateway before the first terminal task;
  - the live-or-frozen web question for web tools.
- Memory and `CLAUDE.md` pointers to this file removed.
- **This file is deleted.**

**Check:** you close Phase 2.

**Result:** —

---

## Open research (not built in Phase 2)

**The platform line.** The harness writes "You run on <OS>." into the system prompt, from `new Harness({ platform
})` or, without it, the machine's OS (`vendor/qvac-harness/lib/prompt.ts`). The same setting also decides which
skills are offered and how some tools behave. Decided on 2026-12-09: do not change it until we know everything it
controls. Questions:
- What does `platform` change in the harness: prompt line, skill filtering, `exec`, storage paths, GPU choice, more?
- Which platforms does qvac deploy on?
- What should training runs present? For terminal tasks the container's "Linux" is true and needed; for app tasks
  it may be better to vary or omit. Must be settled before Phase 3 collects training data.

---

## Change log

| Date | Change |
|---|---|
| 2026-12-09 | Created from the Phase 2 discussion: Foundry (control + runner), the event log, the runner container and networks, model proxy, terminal reader |
| 2026-12-09 | 2.0 closed. Folder names `foundry/runner/` and `src/foundry/` confirmed. The runner keeps relative imports of the harness instead of the `@qvac/harness` link docs/03 once listed (notes02 option 2 instead of option 1). The CLI uses argparse |
| 2026-12-09 | 2.1 decisions: the `task.yaml` loader is Python only (the runner reads `spec.json` from 2.2, so it needs no YAML parser); no `version` field; the task hash covers `task.yaml` and `verifier.py` only (not `task.md`, `gates.json`) |
| 2026-12-09 | 2.2 built (draft): control resolves the model entry into `spec.json`; the runner reports back in `runner-report.json`; the runner's environment is built from nothing; `--timeout` added; experiment 02, `control.ts`, `infra.ts`, `dotenv.ts` deleted |
| 2026-12-09 | 2.1 and 2.2 closed by the owner. From now on Claude closes a sub-phase once its check passes; verifier sign-off and gate rules stay the owner's |
| 2026-12-09 | 2.3 decisions: the event log replaces `model.jsonl`, `wire.jsonl` and `runner-report.json`; inference calls captured on every run; `attempt.json` built from the log |
| 2026-12-09 | 2.3 closed by Claude. Changes from the plan: a separate `today` line; line content under `data`; the runner's report is a log line; `jsonschema` a main dependency; control, not the runner, records the harness commit |
| 2026-12-09 | 2.4 decisions (owner): the harness version check warns and records, never refuses, and there is no `--dev`; harness `error` events are INFRA except the remote budget and a context overflow, which stay FAIL |
| 2026-12-09 | 2.4 closed by Claude. Changes from the plan: the harness check warns instead of refusing; the allowlist is checked on every model request and on every `inference-call` event; the env's tools are compared with the task's by name at bridge setup |
| 2026-12-09 | 2.5 decisions (owner): the host gateway is probed and recorded in 2.5 and closed in 2.6, whose check asserts it; no source mount for development: `foundry run` builds the image when its tag is missing; `--model local` without `--host` is refused |
| 2026-12-09 | 2.5 closed by Claude. Changes from the plan: no dev mount; `foundry build`; the image copies the harness working tree and its tag marks local changes; the platform is in the runner's `start` line; the host gateway reaches the published ports until 2.6 |
| 2026-12-09 | 2.6 decisions (owner): do it in Phase 2; the key moves to a proxy but the internet stays open (web tools later); the host gateway stays open, recorded, and is closed before the first terminal task |
| 2026-12-09 | 2.6 closed by Claude. Changes from the plan: internet open and host-gateway probe print-only (owner); one proxy per attempt from the runner image; `bitdeer.ts` split out; `spec.json` v3 with `modelUrl` |
