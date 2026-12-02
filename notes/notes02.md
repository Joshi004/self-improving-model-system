# Notes 02: qvac-harness in SIMS, environments, MCP, app stack

Written 2026-12-03, covering 2026-12-02 and 2026-12-03. Continues `notes01.md`.
The phased plan is in `docs/03-trajectory-framework-plan.md`.

---

## 1. Decisions

| Date | Decision |
|---|---|
| 2026-12-02 | The user works directly with Tether. SIMS will eventually live inside Tether. |
| 2026-12-02 | SIMS uses **Tether's qvac-harness repo directly**, as a git submodule pinned to one commit. **No fork.** A needed change goes on a branch in `tetherto/qvac-harness`, with a PR. |
| 2026-12-02 | Node 24.23.0 for SIMS (via `.nvmrc`); the nvm default stays 24.1.0. Bun 1.4.4 for working on the harness. |
| 2026-12-03 | Each environment (app) is a **Docker Compose project** that can go up and down. |
| 2026-12-03 | App stack for every environment: **React + TypeScript + Vite** frontend served by **nginx**, **FastAPI** backend, **Postgres 16**, an **MCP server** as the agent door. |
| 2026-12-03 | The first agent door is **MCP tools**. Browser-as-text comes later; screenshots and clicks only if needed. |
| 2026-12-03 | `notes02-fork-plan.md` was deliberately deleted; this file replaces it. |

---

## 2. qvac-harness inside SIMS

### What `vendor/qvac-harness` is

- **A full, independent git clone** of `git@github.com:tetherto/qvac-harness.git`, made as a submodule. It is **not** a copy of the user's own clone and **not** a symlink.
- Its git history lives in `SIMS/.git/modules/vendor/qvac-harness` (43 MB). `vendor/qvac-harness/.git` is a one-line pointer file to it.
- SIMS's own repo stores only two things:
  - `.gitmodules`: where to fetch it from.
  - A special entry (mode `160000`) naming **the exact harness commit** to use.
- Current pin: **`9d7193c8`** (2026-12-02, "feat(charts): let create_chart draw a scatter (#1001)").
- On another machine: `git submodule update --init` fetches Tether's repo and checks out exactly that commit.
- The user's own clone at `TetherWorkspace/qvac-harness` is separate and not used by SIMS.

### Working with the pin

```bash
# move the pin forward deliberately
cd vendor/qvac-harness && git fetch && git checkout <commit>
cd ../.. && git add vendor/qvac-harness      # then commit in SIMS

# a harness change: branch in Tether's repo (never edit the pinned commit)
cd vendor/qvac-harness && git checkout -b <branch-from-main>   # commit, push, open a PR
cd ../.. && git add vendor/qvac-harness      # SIMS points at the branch commit until it merges
```

- **Pin, don't follow `main`.** The harness ships nightly, and a trained model learns its exact prompts and formats. So every trajectory records the harness commit.
- **Rejected:**
  - a fork (not needed; branches in Tether's repo instead);
  - the npm package `@qvac/harness@1.3.4` (compiled JS, but only releases and no source to branch; kept as a fallback);
  - depending on the user's own clone (not reproducible).

---

## 3. Toolchain

### Bun and Bare

Both are **JavaScript runtimes** (they run JS/TS outside a browser), like Node.js.

| | Node.js | **Bun** | **Bare** |
|---|---|---|---|
| What it is | The standard runtime (V8 + a large built-in library) | An all-in-one toolkit: runtime, **package manager**, script runner, test runner, bundler | A **minimal** runtime from Holepunch (the Keet/Pear team, Tether's sister company), built to be **embedded in apps**, including iOS and Android |
| Built-in modules | Many | Node-compatible | Almost none. Each capability is a package (`bare-fs`, `bare-fetch`, …), hence ~30 `bare-*` dependencies. |
| Role in qvac-harness | A supported host | **Developer tooling only**: `bun install`, `bun run test`, `bun run example`. No harness code depends on it. | **The main runtime.** QVAC's desktop sidecar and mobile worker run on it, and llama.cpp loads as a Bare native addon. |

- **Hosting from Node still uses Bare:** "on Node the SDK runs inference in its own Bare worker" (`lib/sdk-loader.ts`).
- **Bare-only features:** the PDF tool and PDF text extraction, `compare_documents`, sidecar entries, and the sandbox plugin tests (`docs/runtime-support.md`).
- **SIMS's runner uses Node**, which is easiest to start from Python. The harness logic is the same JS on either runtime.

### Installed (2026-12-02)

| Tool | How | Note |
|---|---|---|
| Node **24.23.0** | `nvm install 24` | The harness needs `^22.21.0 \|\| >=24.9.0`. The nvm default was the alias `24`, which jumped to 24.23.0; it's **pinned back to 24.1.0** because the global `claude` CLI (Claude Code 2.1.220) and `ngrok` live only under 24.1.0. SIMS selects 24.23.0 through `SIMS/.nvmrc` (`nvm use`). |
| Bun **1.4.4** | `npm i -g bun@1.4.4` under Node 24.23.0 | The CI version. No `~/.zshrc` edits; on PATH only when Node 24.23.0 is active. |
| Bare **1.36.0** | Comes with the harness's npm dependencies (`node_modules/.bin/bare`) | No separate install |

In scripts: `export NVM_DIR="$HOME/.nvm"; . /opt/homebrew/opt/nvm/nvm.sh; nvm use 24.23.0`. macOS has no `timeout` command.

### Machine

| | |
|---|---|
| Chip and memory | Apple M4 Pro, 24 GB RAM |
| Models that fit (Q4) | 2B, 4B and 9B easily; 27B tight; 35B-A3B no |
| Docker | Docker Desktop 28.1.1, Compose 2.35.1; 14 CPUs and ~17.5 GB memory for Docker |
| Disk | ~56 GB free |

---

## 4. Harness baseline (pin `9d7193c8`, 2026-12-02)

| Check | Result |
|---|---|
| `bun install --frozen-lockfile` | 295 packages, 58 s, **no tokens needed** (all `@qvac/*` packages are public on npm). `node_modules` = **2.0 GB**. |
| `bun install --cwd bench/knowledge --frozen-lockfile` | Needed for typecheck (CI does it too); 9 packages |
| `bun run typecheck` | ✅ passes |
| `bun run test` (224 s) | ✅ Bare **306/306**, Node **286/286**, add-ons **54/54**, 0 flaky, 0 hung |
| `bun run example parallel` (Qwen3.5-2B, Bare) | ✅ 15 s. Three tool calls in one round, and two runs on one model through `slots: 2`. |
| Harness tree after all of the above | `git status` clean |

The harness's CLAUDE.md says the full suite takes ~15 min on CI and should run locally only when CI can't answer. It took ~4 min here.

---

## 5. Using the harness from SIMS code

### Facts tested in scratch folders

- The harness's package entry points are **TypeScript source** (`"." → ./index.ts`; 115 exports).
- Node 24 runs `.ts` directly, **but refuses TypeScript inside `node_modules`** (`ERR_UNSUPPORTED_NODE_MODULES_TYPE_STRIPPING`).
- A symlink `node_modules/@qvac/harness → vendor/qvac-harness` **works**. `Harness`, `CompletionEngine`, the `ModelRoundPort` type and `@qvac/harness/plugins/mcp` all load with plain `node`.
- npm's `file:` dependency creates exactly that symlink and **writes nothing into the linked folder**, so the harness keeps its own Tether-locked `node_modules`.

### Options

| # | Option | Verdict |
|---|---|---|
| **1** | **`runner-ts/package.json`: `"@qvac/harness": "file:../vendor/qvac-harness"`** (symlink) | **Recommended.** Tether's exact dependency set, source and branches, no build step, normal package name. |
| 2 | Relative imports (`../vendor/qvac-harness/index.ts`) | Works; what the experiments use now. Fallback. |
| 3 | Compile (`build:lib` → `dist-lib/`) and depend on the build | Only if needed: a rebuild per pin, and 25 peer packages to install ourselves (risk of two SDK copies) |
| 4 | Git-URL dependency | ❌ Copies TS into `node_modules`, which Node refuses, and ignores Tether's lockfile |
| 5 | npm package `@qvac/harness` | Fallback; not the pinned source |
| 6 | A workspace with SIMS as the root | ❌ Would replace Tether's lockfile and break the harness's root-level setup |
| 7 | Our code inside the submodule | ❌ Modifies the harness |

Rules for option 1:
- `runner-ts` **never** installs `@qvac/*` or `bare-*` packages itself, so there's exactly one SDK copy.
- One setup script (`scripts/setup-harness.sh`):
  - `submodule update --init`,
  - `nvm use`,
  - `bun install --frozen-lockfile` in `vendor/`,
  - `npm install` in `runner-ts`,
  - check the harness `git status` is clean.
- The runner records `git -C vendor/qvac-harness rev-parse HEAD` in every trajectory.
- Python ↔ runner: one `node` process per attempt, with JSON lines on stdout. A long-lived service only if start-up cost matters.

**Status:** not yet set up. `runner-ts/` doesn't exist yet.

---

## 6. Working on SIMS and the harness together with Claude

- One Claude session in SIMS sees both code bases. Searches from SIMS show 1,866 harness files and **none** from its `node_modules`, because its `.gitignore` is respected.
- The harness's `CLAUDE.md` should apply when Claude works on files under `vendor/qvac-harness`. Its rules:
  - **No `Co-Authored-By` trailer and no AI attribution** in harness commits or PRs.
  - **Branch names never contain `claude`, `codex` or `cursor`.**
  - Branch from `main` and open the PR against `main` (except stacked PRs).
  - Run `bun run lint` and the tests covering a change, under Bare and Node, before calling it done. A non-trivial change ships tests.
  - **The shipped API is stable:** never remove or rename an export, option or field. New behaviour arrives on a new route or an opt-in option.
  - `spec/` is generated (`bun run build:schema`); never hand-edit it.
  - Comment only what the code can't say. A module's entry is its API. Lasting decisions go in `docs/decisions/` (an ADR).
- **The harness ships Claude skills** in `.claude/skills/`: `js-house-style`, `kvcache`, `pr-create`, `pr-review`, `gh-stack`, `release`, `asana`. They don't load from a session started in SIMS.
- **Proposed, not done yet:**
  - a short `SIMS/CLAUDE.md` describing the two-repo rules;
  - symlinks for `js-house-style`, `kvcache`, `pr-create` and `pr-review` in `SIMS/.claude/skills/`.

---

## 7. Experiment 01: `experiments/01-hello-harness.ts`

Run: `cd SIMS && nvm use && node experiments/01-hello-harness.ts` (local Qwen3.5-2B; Node host, Bare inference worker).

- **Part 1, plain chat:** "Reply with one word: hi" → `hi`. 11.6 s, mostly model loading; 108 tok/s.
- **Part 2, a task with tools.** Three in-memory to-dos (two overdue), the tools `list_tasks` (read) and `complete_task` (write, goes through `approve`), and the prompt "Mark every overdue task as done."
  - The model called `list_tasks`, then `complete_task(1)` and `complete_task(3)` in one round, then `list_tasks` again to check, and explained correctly why task 2 wasn't overdue.
  - The verifier read the state: `done=[1,3]` → **PASS**.
  - 1,146 tokens, 9.4 s, 135 tok/s. 22 s for the whole script.
- How it maps to SIMS: the in-memory list becomes the app's database in Docker; inline tools become the MCP server; `approve` becomes the runner's auto-allow plus a record; printed events become the trajectory; the state check becomes the task's verifier.
- Earlier run, `example parallel` (Bare): the 2B model made three calls, then asked "what next?" instead of answering, a typical small-model slip.

---

## 8. Environment design

### One environment = one app, with two doors

```
 RUNNER MACHINE
  Orchestrator (Python) ──control door (hidden, token)──┐
  Runner (qvac-harness) ──agent door (MCP)──────────────┤
                                                        ▼
  ┌──────── Compose project "todo" (fresh per attempt) ─────────────┐
  │ frontend (React, nginx)  :3000  ◄── a person watches live       │
  │ backend  (FastAPI)       :8080  REST API + app rules            │
  │                                 + activity log of every change  │
  │ db       (Postgres 16)   internal only, seeded                  │
  │ mcp      (FastMCP)       :8000  ◄── agent; calls the backend API│
  │ control API              reset / seed / verify / health (token) │
  └─────────────────────────────────────────────────────────────────┘
  Model: local GGUF, or remote (Bitdeer / vLLM) through modelRound
```

| Part | Who uses it | Notes |
|---|---|---|
| Backend + DB | Everything | The DB is the "world state" the agent changes |
| Frontend | People debugging, watching live; later GUI agents | It polls every second; changed rows highlight; an activity log panel shows each action |
| MCP server (agent door) | The agent, through `McpPlugin` | Calls the **backend API**, never raw SQL, so the same rules apply as for UI users |
| Control API (hidden door) | Only the orchestrator | Reset or seed for a task; run the verifier against the real DB |
| qvac-harness + model | — | **Outside** the environment. The harness is the agent; the environment is its world. |

### One attempt

1. Start a fresh Compose project with the task's seed.
2. Wait for health.
3. Start the runner (harness + `McpPlugin` → the env's MCP URL + model + profile).
4. The agent works; everything is recorded.
5. `/verify`: is the expected end state reached, with nothing else changed?
6. Save the trajectory and verdict; `compose down -v`.

Ten attempts are ten projects from the same images, started identically, run in parallel on their own ports.

### Containers: decided

- **SQLite never needs a container.** It's a file. **Postgres** (chosen, for realism) is a server and gets its own service.
- **Every environment is a Compose project.** Our own apps use frontend + backend + db + mcp. Real off-the-shelf software (with Postgres or Redis) fits the same shape, and multi-app tasks become several projects on one network.
- **Reset now:** `docker compose down -v && up` (~3–5 s, while Postgres initialises). **Later, for big batches:** copy from a template database (under 1 s).
- **Securing the control door:**
  - A secret token known only to the orchestrator.
  - The harness's network-access rules stop built-in tools that can make requests (`http_request`, `web_fetch`, `exec`) from reaching environment ports.

### The contract every environment meets

Images + seed data + agent door + `/reset` + `/verify` + `/health`. The orchestrator is generic and doesn't care what the app is.

| Environment type | Inside | Agent door | Verifier checks |
|---|---|---|---|
| App (to-do, CRM, email, calendar) | Backend + DB + frontend | MCP tools | DB state |
| Office / files | A `/workspace` of `.docx`, `.xlsx`, `.pdf` files | **qvac-harness's own built-in file and office tools**, with the folder mounted and granted. These are the tools the deployed model uses in the QVAC app; don't wrap them in MCP. | File contents |
| Web / browser | Web app + headless browser | Text tools first (`web_fetch`, `http_request`, browser MCP); screenshots later | App state or page |
| Terminal / coding | Repo + shell | A shell **inside** the container | Tests, files |
| Multi-app | Several Compose projects on one network | Several MCP servers | State across apps |

### Planned layout

```
envs/
  _template/                 shared stack config copied by every app
  todo/
    compose.yaml
    db/seed.sql
    backend/   Dockerfile, app (FastAPI)
    frontend/  Dockerfile (Node build → nginx), React app, nginx.conf
    mcp/       Dockerfile, server.py (FastMCP)
tasks/
  todo/001/  task.yaml, verifier.py, golden/, near_miss/
```

---

## 9. MCP (Model Context Protocol)

### What it is
- An open standard (Anthropic, 2024; now widely used) for offering tools to AI agents.
- The **environment is the server**; **qvac-harness is the client**.
- Messages are JSON-RPC 2.0 over HTTP.

```
harness ── initialize ──► server
        ── tools/list ──► [name, description, input JSON schema] for each tool
           (the harness shows them to the model as <server>__<tool>, e.g. todo__complete_task)
        ── tools/call {name, arguments} ──► server runs a function (calls the backend API)
        ◄─ result content (text/JSON) ── goes back to the model
```

### qvac-harness's MCP plugin (checked in `plugins/mcp/`)
- **HTTP only** (`url` is http or https; no stdio). It uses Streamable HTTP: accepts JSON or event-stream responses and keeps an `Mcp-Session-Id`.
- Options:
  - `servers: [{ name, url, auth?, defer? }]`;
  - `generic` (adds `mcp_call`);
  - `credentialStore`;
  - `setupTimeoutMs` (10 s);
  - `read`.
- **Every named server tool asks `approve`.**
- **`defer` default:** the model first sees only tool *names* and loads the full definitions with `tool_search`; `defer: false` sends them whole. Student-shaped runs should keep the default, since small models see this when deployed.

### Building a server
- The official Python package `mcp` (its `FastMCP` helper) handles the protocol. A tool is a decorated Python function: name → tool name, docstring → description, type hints → input schema.
- `mcp.run(transport="streamable-http", port=8000)`; the harness connects to `http://…:8000/mcp`.
- The to-do server is about **50–80 lines**.

```python
from mcp.server.fastmcp import FastMCP
import httpx
mcp = FastMCP("todo")
api = httpx.Client(base_url="http://backend:8080")

@mcp.tool()
def complete_task(task_id: int) -> str:
    """Mark one task as done."""
    r = api.post(f"/tasks/{task_id}/complete")
    if r.status_code == 404:
        return f"Error: no task with id {task_id}. Call list_tasks to see valid ids."
    return f"Task {task_id} marked done."
```

- **Testing without a model:** the MCP Inspector (`npx @modelcontextprotocol/inspector`) lists the tools and calls them by hand.

### Tool design: the real skill
- Mirror what a user can do in the UI. Go through the backend API. Never offer raw SQL or anything the verifier uses.
- Write descriptions like documentation; the model only knows what they say.
- Return errors that help recovery (valid ids, valid values). This is how the harness's "repair through feedback" works.
- Size tools sensibly: not one per column, not one that does everything.

---

## 10. Agent doors

| Door | How the agent acts | Model | Pros | Cons |
|---|---|---|---|---|
| **Tools / API (MCP)** | `complete_task(7)` | Any text model | Fast, cheap, reliable, easy to record | Someone must build the tools |
| **Browser as text** | Page as an accessibility tree (buttons and fields with ids); "click e12", "type into e15" | Text model | Works on any frontend without new tools | Long page texts fill small windows; slower |
| **Screen (GUI)** | Screenshot → `click(x,y)` / type → new screenshot | **Vision model** trained to locate things on screen (like Holo4) | Works on anything visible, including desktop apps | Image tokens, slower, harder to train |

- Browser-as-text can itself be an MCP server (Microsoft's Playwright MCP), so qvac-harness can use it unchanged.
- **qvac-harness has no screenshot or click tool today.** The screen door needs a new plugin and a vision student. qvac supports vision models through projection files (`Qwen3.5-2B.mmproj` is in the cache).
- **One environment can offer all three doors.** The verifier checks the **database**, not the door, so tasks and verifiers carry over. That's why apps get a real frontend from the start.
- **Order:** MCP first (matches qvac deployment and small models), browser-as-text second, screenshots third (a separate project, if Tether wants a computer-use model).

---

## 11. App stack, the same for every environment

| Layer | Choice |
|---|---|
| Frontend | **React + TypeScript + Vite**, **Tailwind CSS**, **TanStack Query** (data fetching; `refetchInterval` for the live view) |
| Serving | **nginx**: a two-stage Docker build (Node builds `dist/`, the final image is nginx with ~50 MB of static files). nginx also forwards `/api` to the backend: same origin, no CORS. |
| Backend | **FastAPI** (Python). It publishes OpenAPI automatically, and the frontend generates its TypeScript types from that, so they can't drift apart. |
| Database | **Postgres 16** |
| Agent door | **FastMCP** server (Python) calling the backend |
| Packaging | One **Docker Compose** project per app |

- **React and nginx aren't alternatives.** React is how the page is written; Vite compiles it to static files; nginx serves them.
- **Why React rather than hand-written HTML:**
  - one shared UI kit across all apps;
  - realistic single-page-app behaviour for the later browser and screenshot doors;
  - LLMs generate React + TS reliably (task and env factory);
  - easy live view;
  - typed API contract.
- **The cost:** a build step (~30–60 s the first time) and more files per app.
- **UI rules:**
  - Accessible, meaningful HTML (real buttons, labelled inputs, headings, ARIA roles), because the browser-as-text door reads it.
  - Predictable rendering (fixed fonts, no random animations, stable layout), so the same state gives the same screenshot.
- **Skipped:** Next.js (its own server, not needed). Optional later: shadcn/ui components.
- The to-do app is built as the **template** (`envs/_template/`), and CRM, email and calendar copy it.

---

## 12. Other items

- **Subagent models (checked 2026-12-02):**
  - No custom agent files, and no plugin agents enabled. The only subagent used was the built-in `web-fetch` (twice), with no model override; the main model is Opus.
  - Options offered, not chosen:
    - (A) `CLAUDE_CODE_SUBAGENT_MODEL` in `~/.claude/settings.json` (variable name to verify);
    - (B) a memory rule to run `web-fetch` on Sonnet.
- **`/usage` flags:** never shared in the chat, so not addressed.
- **First SIMS commit `ada673a`** (2026-12-02, by the user) includes the submodule, `.nvmrc`, docs, notes and code. `.env` is not committed.

---

## 13. Open items

- The relationship between `docs/01-self-improvement-roadmap.md` (the 9-week math/GRPO plan) and the trajectory framework: replaced, paused or parallel?
- Setting up `runner-ts` (option 1), `scripts/setup-harness.sh`, `SIMS/CLAUDE.md` and the harness skill symlinks.
- The Bitdeer spending cap (before the GLM runs); GLM-5.3 and Bitdeer terms for training on outputs.
- Student models and their deployment windows, for the profiles.
- The open harness questions for remote runs (notes01 §11): model lookup, token counts, tool-result caps.
