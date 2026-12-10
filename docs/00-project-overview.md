# 00 — SIMS project overview: what we are building and where we are

**As of:** 2026-12-09. A plain-language map of the whole project. Read this first. The other documents have the
detail; section 12 says which one to open for what.

---

## 1. The goal in one paragraph

Tether's QVAC app runs AI models through **qvac-harness**, its agent runtime. The models it runs on a phone or
laptop are small (for example Qwen3.5-2B), and small models are bad at multi-step tool work. SIMS is the system that
makes them better. A strong model (the **teacher**, GLM-5.3) does realistic tasks inside qvac-harness. Every attempt
is recorded, and a strict checker decides which attempts were really correct. The correct recordings become training
data for the small model (the **student**). Later, the student generates its own data and improves in rounds. That
last step is the "self-improvement" from the paper the project started from (Yang et al. 2026, the PDF in this
folder).

What we have today is the first slice: one app, one task, a teacher and a student that can both be run on them, and
a checker we trust. Training has not started.

---

## 2. Words used everywhere

| Word | Meaning in this project |
|---|---|
| **Environment** (env) | An app the agent works in, running in Docker. Today there is one: the to-do app (`envs/todo/`). |
| **World state** | The app's database. The only thing that counts as "what the agent did". |
| **Task** | One job for the agent in one environment: a prompt plus a checker. Lives in `tasks/<env>/<id>/`. |
| **Verifier** | The task's checker (`verifier.py`). It reads the database after the run and says PASS or FAIL. It never looks at what the model *said*. |
| **Gates** | Tests for the verifier itself (`gates.json`). They prove the verifier fails on the start state, passes on correct end states, and fails on near misses. |
| **Harness** | qvac-harness (`vendor/qvac-harness`). It runs the agent loop: sends the conversation to the model, runs the tools the model picks, sends the results back, and repeats. |
| **Foundry** | The application that runs attempts and records them (`uv run foundry run <task>`). Two parts: **control** (Python, `src/foundry/`), which holds the control token, checks and resets the app, verifies and labels; and the **runner**. Built in Phase 2. `uv run foundry show <attempt>` reads an attempt back. |
| **Runner** | Foundry's TypeScript half (`foundry/runner/run.ts`): reads a `spec.json` from control, sets the harness up, connects it to the environment's MCP door and the model, and records the run. It never holds the control token. |
| **Attempt** | One run of one task by one model, from reset to verdict. It produces one folder in `runs/`. |
| **Trajectory** | The full record of an attempt: every model request and answer, every tool call and result, the verdict. This is the future training data. It is kept as the attempt's event log (§10) and read with `uv run foundry show`. |
| **Teacher / student** | Teacher: the strong remote model that does the tasks (GLM-5.3 on Bitdeer). Student: the small model we want to train (Qwen3.5-2B). |
| **Window** (context size) | How many tokens the student can hold at once. The teacher's runs are limited to the student's window, so the recordings look like what the student will face. |
| **Fold / summary** | When the conversation gets close to the window, the harness replaces the older part with a short summary written by the model. |
| **Label** | The outcome of an attempt: **PASS**, **FAIL** (the model got it wrong), or **INFRA** (our setup broke; the attempt is thrown away, never used as data). |

---

## 3. The pieces and how they connect

```
                     Your Mac
 ┌──────────────────────────────────────────────────────────────────────────┐
 │                                                                          │
 │  uv run foundry run todo/001     Foundry control (src/foundry/)          │
 │       │   holds the control token; health, reset, date, verify, label    │
 │       │                                                                  │
 │  ┌────┼──────────────────────── Docker ─────────────────────────────┐    │
 │  │    ├─ spec.json ─► runner container (foundry/runner/, no token)  │    │
 │  │    │                  qvac-harness (the agent loop)              │    │
 │  │    │                   │ model rounds        │ tool calls        │    │
 │  │    │                   ▼                     ▼                   │    │
 │  │    │       model proxy ─► Bitdeer bridge (foundry/runner/        │    │
 │  │    │       (holds the key)          bridge.ts)                   │    │
 │  │    │                                     │ agent network         │    │
 │  │    │   envs/todo (one Compose project)   ▼          networks     │    │
 │  │    │     mcp       :8100  agent's door (5 tools)    app, agent   │    │
 │  │    │     backend   :8180  REST API, the DB's writer app          │    │
 │  │    │     db               Postgres: the world state app          │    │
 │  │    │     frontend  :3100  web page you watch live   app          │    │
 │  │    └───► control   :9100  hidden door: health,      app          │    │
 │  │  reset/verify             reset, verify (token)                  │    │
 │  └──────────────────────────────────────────────────────────────────┘    │
 │                                                                          │
 │  runs/<attempt>/  events.jsonl (everything, in order) · spec.json ·      │
 │                   attempt.json (a summary built from the log);           │
 │                   mounted into the runner at /attempt                    │
 │  --host: the runner runs with node on the Mac instead (local Qwen)       │
 │                                                                          │
 └──────────────────────────────────────────────────────────────────────────┘
```

Three rules shape this layout:

1. **The agent and the environment are separate.** The harness runs in its own container (since Phase 2.5), on a
   network where the only app service is MCP: it cannot reach the backend, the database or the control door. The
   agent can only use the MCP tools. Reset and verify go through a different, token-protected door that only
   control holds. The runner holds no model key either (since 2.6): a small model proxy, one per attempt, holds it
   and forwards the runner's model requests to Bitdeer. The runner's network does reach the internet (decided on
   2026-12-09, so web tools can come later), and with it the Mac's published ports; the control door still needs
   the token, and closing that way to the host is a must-fix before the first terminal (`exec`) task.
2. **The verifier checks the database, not the model's words.** A model that says "done" but didn't change the
   right rows fails.
3. **Everything happens inside qvac-harness**, at a pinned version, with the student's window. That way the
   recordings match what the student will meet when it is deployed.

### Why there is a "bridge"

qvac-harness has its own MCP plugin, but it deliberately refuses to connect to servers on `localhost` or private
networks (a security rule for users' devices). Our environment runs on `localhost`, and on a private Docker network
as the runner's container sees it (`http://mcp:8000/mcp`). So the runner builds the MCP
tools with the plugin's own code, which gives the same names and descriptions the model would see in deployment,
and replaces only the network part with a fetch that can reach exactly one URL: the environment's MCP server. That
is the bridge.

---

## 4. One attempt, step by step

This is what `uv run foundry run todo/001` does. Steps 1–4 and 7–8 are Foundry control (Python, on your Mac,
with the control token); steps 5–6 are the runner, in its container, which never sees the token.

1. **Load the task and pick the model.** Control reads `tasks/todo/001/task.yaml` (prompt, tools, run settings)
   and the model entry: `--model glm-5.3`, or the `"model"` in `config/runner.json`.
2. **Health check.** Asks the control door whether the environment is up. If not, the attempt is labelled INFRA and
   nothing else runs.
3. **Reset.** The control door wipes the database, loads `envs/todo/db/seed.sql`, and saves a copy of the seeded
   state. The verifier later compares against that copy.
4. **Read the world's date and write the spec.** The app's "today" is fixed at 2026-12-03 (`SIMS_TODAY`). Control
   reads it (`GET /meta/today`) and writes `runs/<attempt>/spec.json`: the task's prompt, tools and hash, the date,
   the model entry, the MCP URL. No secret goes in it.
5. **Start the runner.** By default in a container (`src/foundry/container.py`): control builds the runner's image
   when its tag is missing (the tag is the harness commit plus a hash of the runner code, so it names what ran), then
   runs `foundry/runner/compose.yaml`'s `runner` service in the env's Compose project, on its agent network, with
   `runs/<attempt>/` mounted at `/attempt`. Its environment holds only the harness's own `QVAC_*` settings. For a
   remote model, control first starts a model proxy (`foundry/runner/model-proxy.ts`, one per attempt, removed
   after it), which holds the Bitdeer key; the spec's `modelUrl` points the runner at it. With `--host` it runs as `node foundry/runner/run.ts runs/<attempt>/spec.json` on
   the Mac instead (local models need this: Docker on macOS has no GPU), with `PATH`, `HOME` and, for a remote
   model, the Bitdeer key. It freezes the
   harness clock at the spec's date (the model sees "Thursday 2026-12-03" whatever day you run it), and the bridge
   lists the MCP server's tools (as many as the task lists).
6. **Run.** The harness sends the prompt to the model, runs the tools it calls, and loops. On the way:
   - if a remote model is used, each model round goes to Bitdeer while the harness still runs the loop;
   - if the conversation fills the student's window, the harness asks the model for a summary and continues with it;
   - after `max_tool_rounds` tool rounds (task.yaml; 10 for todo/001) the model gets one last turn with no tools.
   Everything the runner sees goes into the attempt's event log as it happens (§10); its last line is its report
   (anything that went wrong on our side). Then it exits.
7. **Health check again**, then **verify.** The control door loads `tasks/<task>/verifier.py` and runs it against
   the real database.
8. **Label and save.** Control decides PASS / FAIL / INFRA from the health checks, the runner's report and the
   verdict, writes the log's closing lines and `attempt.json`, and exits 0 / 2 / 3 (1 when no attempt could start:
   unknown task or model, no Docker, a stack started without the agent network, a local model without `--host`, or
   with `--host` the wrong `node`). A runner that hangs is stopped after `--timeout` seconds (default 1800), its
   container removed, and the attempt is INFRA.

---

## 5. Task and Foundry: how they relate

- A **task** is data: *what* to do and *how to judge it*. A task folder holds:
  - `task.yaml`: the task as data: the prompt, the doors and tools the model may use, the run settings. Read by
    Foundry control (`src/foundry/task.py`), which also fingerprints it with `verifier.py` as the task hash.
  - `task.md`: for people. The prompt, the intent, the traps, the answer key.
  - `verifier.py`: the expected end state.
  - `gates.json`: tests that prove the verifier is right.
- **Foundry** is code: *how* to run an attempt. One command runs any task with any model:
  `uv run foundry run todo/001 --model glm-5.3`. A new task needs no code change.
- They connect in two places: control reads `task.yaml` and hands its prompt, tools and run settings to the runner
  through `spec.json`; and at the end control asks the env's control door to run the task's `verifier.py`.

`experiments/01-hello-harness.ts` was the very first test (a local model calling one tool inside the harness). It
is kept as a record; attempts are run with `foundry run`.

---

## 6. How a verifier works

A verifier lists only the changes the task should cause. Shared code (`src/sims/verify/`) does the rest: it compares
**every table and every column** with the seeded copy, so any change the verifier didn't list is a failure.

```python
Change("tasks", 5, done=True)                         # this row must end with this value
Deleted("tasks", 108)                               # this row must be gone
# anything else that differs from the seed → FAIL ("unexpected")
# a listed change that didn't happen       → FAIL ("missing")
```

Only the end state counts: if the agent changes something and changes it back, that is a warning, not a failure.

**Gates** check the verifier before any model run. `uv run pytest tests/test_task_gates.py` replays each case in
`gates.json` against the real app. The correct end states must PASS; each near miss must FAIL with the expected
reason. This idea comes from H Company's task factory: it is the main defence against a model being rewarded for
the wrong thing.

You own the verifiers (`docs/02`): Claude drafts them, you review and sign off.

---

## 7. The to-do environment

`envs/todo/`: lists (Work, Home, Errands) and tasks (title, notes, due date, priority, done). Every write is logged in
an activity table with who made it.

| Service | Port | Used by |
|---|---|---|
| frontend | 3100 | you: a web page that refreshes every second and highlights rows as the agent changes them |
| backend | 8180 | everything; the only part that writes to the database |
| mcp | 8100 | the agent: `list_tasks`, `create_task`, `update_task`, `complete_task`, `delete_task` |
| control | 9100 | Foundry control only: `health`, `reset`, `verify` (needs the token) |
| db | none | Postgres 16; seed in `db/seed.sql` |

Two networks: `app` holds every service; `agent` holds only `mcp` and, during an attempt, the runner. A stack
started before Phase 2.5 has neither: restart it (`docker compose up -d` in `envs/todo`).

The seed has 15 tasks across the three lists. `envs/_template/` is the starting point for the next app.

---

## 8. The tasks

### todo/001: "Mark every overdue task in my Home list as done."

Short task. The right answer is to complete tasks 5 and 6 only. Traps: task 8 is due *today* (not overdue), task 7 is
already done, and tasks 1 and 11 are overdue but in other lists.

Results so far:
- Local Qwen3.5-2B: 2/3 with all tool schemas shown up front; 0/3 when it must search for tools first (the
  deployment default).
- GLM-5.3 and GLM-5.3-Flash: PASS, once the date fix (step 4 above) was in; GLM-5.3-Flash also PASSes with the
  runner in its container, through the model proxy.

The verifier was signed off by you on 2026-12-09.

### todo/002 (deleted)

A long test task, built to make a remote run summarise during real work: 30 Work tasks with long notes. In two
GLM-5.3 runs at a 16K window it summarised twice per run, and the summaries kept the facts it needed. Both runs
failed on the harness's 10-tool-round limit. It was deleted on 2026-12-09 with everything it added; what it showed
is in `notes/notes04.md` §8.

How summaries show up: the harness sends no event for this kind of summary, so in a run they are visible only as
the event log's `model` lines whose `data.kind` is `summary` (the summary requests).

---

## 9. Models

All set in `config/runner.json` (explained in `config/README.md`). Pick one per run with `uv run foundry run <task> --model <name>`.

| Name | What it is |
|---|---|
| `local` | Qwen3.5-2B running on your Mac inside the harness. This is the student. |
| `glm-5.3` | Teacher on Bitdeer, limited to a 32K window (the student's). |
| `glm-5.3-flash` | A smaller, faster GLM; currently the default. |

How a remote model plugs in: the harness has a hook (`modelRound`) for "someone else answers this round". Our
`foundry/runner/openai-round.ts` uses it to send each round to Bitdeer. The harness keeps everything else: tools,
summaries, nudges, limits. Each run is capped at 60 requests and 1.5M tokens.

Summaries for remote models needed a harness change: until now, only local runs summarised. That change is on the
harness branch `sims-research` on tetherto/qvac-harness, pushed and merged with main; SIMS points at it. No pull
request to Tether's main yet.

There is also the self-hosted Qwen3.8 on the GPU cluster (through a tunnel, `localhost:18012`). It has no tool
calling, so it is not used for tasks yet.

---

## 10. What gets recorded for every attempt

`runs/<attempt>/`, where the attempt id is `<UTC time>_<env>-<id>_<6 random hex>`, e.g.
`2026-12-09T11-38-14Z_todo-001_3b465d`:

| File | Contents |
|---|---|
| `events.jsonl` | **The event log**: everything that happened in the attempt, one JSON object per line, in order. The single raw record: everything else is built from it. |
| `spec.json` | What control handed the runner: prompt, date, model entry, MCP URL, tools, run settings, and the `seq` its log lines start at. No secrets. |
| `attempt.json` | A short summary, built from the log by control (`src/foundry/events.py`, `summary`): task and hashes, model, date, label and reasons, the verdict, health, tool and token counts. |

Every line of the log is `{v, seq, t, source, kind, data}`: `seq` is one counter across the whole attempt, `source`
says who saw it, and `data` holds that source's own record.

| Source | What it records |
|---|---|
| `control` | `attempt-start` (task and hash, env and hash, SIMS and harness commits, the runner image's tag and id, model, prompt, doors, tools), `health`, `reset`, `today`, `runner-start` (host or container), `runner-exit`, `verify` (the full verdict), `label` |
| `runner` | `start` (node, platform: `linux` in the container), `tools` (the definitions the model was offered, and their hash), `approval` (each tool call it allowed), `error`, and `report` last |
| `harness` | every event the harness emits: `inference-call` (each round's request as the harness built it, system prompt included), tool calls and results, metrics, errors; a round's text and thinking pieces joined into one line each |
| `model` | each request to a remote model and its answer, exactly as sent and received |
| `mcp` | each HTTP exchange with the app's MCP server |

Control writes the opening lines, the runner appends its own, and control writes the closing lines after the
runner exits. A log is never rewritten: changes only add fields or kinds, and a change that breaks readers raises
`v`. The line format is `foundry/schema/events.v1.schema.json`; `uv run python -m foundry.events runs/<attempt>`
checks one log against it.

**Reading an attempt:** `uv run foundry show <attempt id | latest>` prints it from the log alone
(`src/foundry/trajectory.py` turns the log into steps, `src/foundry/show.py` prints them):
- a header (task, model and window, date, harness and image versions, whether the log is valid, the label);
- the setup before the first model request;
- the prompt as the model saw it, date stamp included;
- numbered steps: model turns with their tokens, and tool calls with approval, MCP exchanges and result;
- the end of the run, the final answer, the verdict and the label.

Every log line belongs to exactly one part, and a line the reader doesn't know is shown as its own step.
`--thinking` shows the model's thinking, `--setup` the full system prompt and tool definitions, and `--raw` the log
lines under each part. Colour turns off in a pipe or with `NO_COLOR`.

---

## 11. Where we are

The plan has phases (`docs/03-trajectory-framework-plan.md`). Each one is planned in detail only when we start it.

| Phase | What | Status |
|---|---|---|
| 0 | Model access, harness installed and pinned, first tool call inside the harness | ✅ done (12-01 to 12-03) |
| 1 | The to-do environment, todo/001, the shared verifier, the bridge | ✅ done (closed 12-09) |
| 1.5 | The teacher through the harness: Bitdeer connector, model log, remote summaries, date fix | ✅ done (closed 12-09) |
| 2 | Foundry: the task format, control and runner, one event log per attempt, the runner in a container with a model proxy, the terminal reader | ✅ done (closed 12-09) |
| 2.5 | Foundry UI: attempt list, reader, live view, runs from the UI, hand reviews (`uv run foundry ui`) | ⏸ deferred (we stay with the CLI) |
| 3 | Batches: many tasks × many attempts in parallel, one environment each; 15–20 tasks on two apps | ⬜ next |
| 4 | Teacher shaped more exactly like the student (its tokenizer, limits), spending cap per batch | ⬜ |
| 5 | More apps (CRM, email, calendar, files) and a task factory: a model writes new tasks, the gates filter them | ⬜ |
| 6 | Environment factory: a model builds a whole new app from a spec | ⬜ |
| 7 | Distillation: train the student on the recordings, evaluate it inside qvac-harness | ⬜ |
| 8 | Close the loop: the student makes its own data and improves in rounds | ⬜ |

The bridge hardening sheet (`docs/04`) was removed on 2026-12-09. Its Phase 2 items are done: approvals are
recorded, any tool outside the task's allowlist (`exec` included) stops the attempt, and local-model failures are
INFRA. Its Phase 3 items are in the plan: one stack per attempt, and cancelling a run before verify.

Carried forward from Phase 2 (in `docs/03`): close the runner's way to the Mac's published ports before the first
terminal task; decide live or frozen web before web tools; research the harness's platform line before Phase 3
collects training data.

`docs/01-self-improvement-roadmap.md` is the original 9-week math/GRPO training plan. Whether it is replaced, paused
or run alongside this one is still open.

### Waiting on you

- [ ] Commit the Phase 2.7 and 2.8 changes.
- [ ] Later, not blocking: whether to open a PR from `sims-research` to Tether's main; the exact student models and
      their windows (Phase 4).

### Next for Claude

- Phase 3: the plan is `docs/implementation/phase-3.md` (draft). It starts with 3.0 (the platform-line research)
  once you have read it and answered the decisions it needs first (D2–D5).

---

## 12. Map of the repo and the documents

| Path | What it is |
|---|---|
| `docs/00-project-overview.md` | This file. |
| `docs/01-self-improvement-roadmap.md` | The original 9-week GRPO training plan (status open, see §11). |
| `docs/02-learning-mode-agreement.md` | How we work: Claude builds and explains; you own verifiers and evaluation. |
| `docs/03-trajectory-framework-plan.md` | **The current plan**, phase by phase, with a change log. |
| `docs/implementation/` | The zoomed-in plan of the phase in progress (Phase 3's will be `phase-3.md`). Temporary: deleted when its phase closes. `phase-2.5.md`, the Foundry UI, is deferred and kept there. |
| `docs/deferred.md` | What we chose not to do yet, with why and when to look again. A line is added whenever something is deferred. |
| `notes/notes01.md` | Background: the goal, H Company's task factory, how the harness works, distillation ideas. |
| `notes/notes02.md` | The harness inside SIMS, the toolchain, environment design, MCP. |
| `notes/notes03.md` | Phase 1: the to-do app, why the bridge, the verifier structure, first results. |
| `notes/notes04.md` | Phase 1.5: the teacher, how summaries work, the date fix, what todo/002 showed. |
| `envs/todo/` | The to-do app (Docker). `envs/_template/` for new apps. |
| `tasks/todo/001` | The task. |
| `src/sims/verify/` | Shared verifier code (`world.check`). |
| `src/sims/check.py`, `src/sims/models/` | Model connection checks (`uv run python -m sims.check`). |
| `foundry/runner/` | Foundry's runner (`run.ts`, started by control): spec, bridge, Bitdeer connector, clock, logs. Tests in `foundry/runner/test/`. It imports the harness by relative path. `Dockerfile` (its image) and `compose.yaml` (its service, merged into an env's project). |
| `src/foundry/` | Foundry control (`uv run foundry run <task>`, `uv run foundry build`): task loader, the env's doors, the label, one attempt, the runner's container (`container.py`), the event log (`events.py`), the reader (`foundry show`: `trajectory.py`, `show.py`). |
| `scripts/setup-harness.sh` | Fresh clone or check-up: harness submodule, `uv sync`, the runner image and its tests on Linux; with the right Node and Bun, also the harness's dependencies and the runner tests on the Mac (for `--host`). |
| `experiments/` | `01-hello-harness.ts`, the first test, kept as a record. |
| `config/runner.json` | Which model runs, windows, budget. |
| `tests/` | Verifier library tests, the gate test for all tasks, the task format, and Foundry control (label, doors, one attempt with fakes, the event log, the reader). Recorded logs in `tests/fixtures/events/`. |
| `runs/` | One folder per attempt. |
| `vendor/qvac-harness` | Tether's harness, pinned. Changes go on branches in tetherto/qvac-harness. |

---

## 13. Running it yourself

From the `SIMS` folder:

```bash
# 0. once per clone: harness, uv sync, the runner image and its tests (needs git, uv, Docker)
scripts/setup-harness.sh

# 1. start the app (once); watch it at http://localhost:3100
cd envs/todo && docker compose up -d --build && cd ../..

# 2. one attempt, the runner in its container (its image is rebuilt when the code changed)
uv run foundry run todo/001                     # the model in config/runner.json
uv run foundry run todo/001 --model glm-5.3     # another entry, this run only
nvm use && uv run foundry run todo/001 --host --model local   # on the Mac: local models

# 3. read it
uv run foundry show latest                      # or an attempt id; add --thinking, --setup, --raw

# 4. checks that need no model
uv run pytest tests/test_task_gates.py -q     # verifiers against correct and wrong end states
uv run pytest envs/todo/tests -q              # the app and its tools
uv run pytest tests -q                        # task format, Foundry control (+ container probes, stack up)
node --test foundry/runner/test/*.test.ts     # the runner, on the Mac
docker run --rm --entrypoint node $(uv run foundry build) --test 'foundry/runner/test/*.test.ts'  # on Linux
```

Each attempt's files are in `runs/<attempt>/` (§10); `foundry show` reads them, so you rarely need to open them.
