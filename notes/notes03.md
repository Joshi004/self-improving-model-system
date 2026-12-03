# Notes 03: Phase 1, the to-do environment

Written 2026-12-03. Continues `notes02.md`. The plan is in `docs/03-trajectory-framework-plan.md`.

---

## 1. Decisions

| Date | Decision |
|---|---|
| 2026-12-03 | To-do data model: **Medium**. Lists (Work, Home, Errands) + tasks (title, notes, due date, priority, done/completed_at) + an activity log. 5 MCP tools. |
| 2026-12-03 | **MCP door = runner bridge** (§2). Not McpPlugin pointed at localhost, not an ngrok tunnel, not a harness PR (for now). |
| 2026-12-03 | The runner stays on the Mac for local GGUF (Metal). "Runner inside Docker" is an option for remote-teacher batches (Phase 3/4). |
| 2026-12-03 | Host ports 3100 / 8180 / 8100 / 9100 (8080 and 5432 were taken), on 127.0.0.1 only; Postgres not exposed. |

---

## 2. Why the bridge

- **The blocker:** all plugin traffic in qvac-harness goes through a guarded fetch that refuses localhost, private, link-local and metadata addresses. Docker networks are private too.
  - On a user's device, this stops a manipulated model from reaching the router, local services or cloud metadata.
  - The MCP ADR (`vendor/qvac-harness/docs/decisions/2026-10-05-mcp-servers-are-a-plugin-…`) says: "a host cannot configure an MCP server on localhost".
  - So `new McpPlugin({servers:[{url:'http://localhost:8100/mcp'}]})` would add **no tools**.
- **The bridge** (`experiments/02-todo-mcp.ts`):
  1. our runner gets the tool list with McpPlugin's own `listServerTools`;
  2. it shapes each tool with McpPlugin's own `serverTool`, which gives the same `todo__*` names, descriptions, `defer: true` + `group` and `policyVersion`;
  3. it removes `egress` (the egress hook would refuse localhost);
  4. it wraps `execute` so McpPlugin's own `sendMcp` runs with `ctx.fetch` = a fetch that reaches **only** the env's MCP URL.
- **In one line:** the harness calls our function; our function calls localhost. The model picks a tool and its arguments, never a URL.
- **Checked in the harness code:**
  - host tools with `defer: true` go through the same `defers()` → `tool_search` path (`lib/capabilities/sdk-tool.ts`);
  - `mcp-call` is withheld only when the network is off.
- **Fragile point:** `plugins/mcp/server.ts` is internal, not public API. Re-check it on every pin bump. The experiment fails loudly if it moves (import error, or a tool count other than 5).

---

## 3. What was built

| Path | What |
|---|---|
| `envs/todo/compose.yaml` | db, backend, mcp, control, frontend |
| `envs/todo/db/` | Schema with `activity`; seed of 15 tasks, today = 2026-12-03. (The seed snapshot moved to the control service, §10.) |
| `envs/todo/backend/` | FastAPI + psycopg pool. Activity row on every write, actor from `X-Actor`. Errors list the valid values. |
| `envs/todo/mcp/server.py` | `mcp` **2.3.0**. In v2, `FastMCP` was renamed `MCPServer` (`mcp.server.mcpserver`). Host-header check allows `localhost:*`, `127.0.0.1:*`, `mcp:*`. |
| `envs/todo/control/app.py` | Generic: `/health` (open), `/reset` (truncates every table, re-seeds), `/verify` (loads `tasks/<env>/<id>/verifier.py`, read-only connection). Bearer token. |
| `envs/todo/frontend/` | Vite 8 + React 19 + Tailwind 4 + TanStack Query 5. openapi-typescript (TS **5.9**, because openapi-typescript needs ^5) and openapi-fetch. 1 s polling, 2 s row highlight, activity panel. |
| `envs/todo/tests/` | 26 checks: backend, MCP (including the harness's protocol version 2025-03-26), control, verifier gates |
| `tasks/todo/001/` | `task.md` and `verifier.py` (**draft: you own it and sign off**) |
| `envs/_template/` | Generic control service, compose, conftest, frontend shell; skeletons plus a checklist for the rest |
| `experiments/02-todo-mcp.ts` | The bridge + Qwen3.5-2B + reset/verify. `DEFER=0` sends full schemas. Prints the model's thinking as `[think]` lines. |

Checks run:
- step 1: 5 backend tests;
- step 2: UI checked in the browser (a live outside change highlights within about 0.5 s and clears after about 2 s);
- step 3: MCP tests;
- step 4: control tests and gates;
- step 5: 6 agent runs.

---

## 4. Experiment 02 results (Qwen3.5-2B Q4_K_M, local, 2026-12-03)

Task: "Mark every overdue task in my Home list as done." Targets: 5 and 6. Traps: 7 (already done), 8 (due today), and overdue tasks in other lists (1, 11).

| Mode | Run | Verdict | Calls | Note |
|---|---|---|---|---|
| deferred (default) | 1 | FAIL | tool_search, list_tasks ×6 | Never loaded `complete_task`; described the answer instead |
| deferred | 2 | FAIL | …, tool_search, complete_task(5), … | Loaded it late, completed only 5 |
| deferred | 3 | FAIL | tool_search, list_tasks ×6 | Same as run 1 |
| `defer: false` | 1 | **PASS** | list, complete 5, complete 6, list | |
| `defer: false` | 2 | **PASS** | list, complete 5, complete 6 | 10 s |
| `defer: false` | 3 | FAIL | list, 5, 6, list, 8, 9, 10 | Over-completed (read by hand below) |
| deferred | 4 (with thinking shown) | FAIL | tool_search, list_tasks(Home), list_tasks(Home, done=true) | Knew it needed `complete_task`, never loaded it, claimed success (§6) |

- **A failure read by hand (`defer: false`, run 3):** after completing 5 and 6 correctly, the model listed the open Home tasks again and drifted from "overdue" to "everything left". It completed 8 (due today), 9 (due 12-15) and 10 (no date), then said "Your Home list is now complete." The verifier named exactly 8, 9 and 10.
- **The verifier gave the right verdict in all 6 runs.**
- **Finding:** with the deployment default (deferred MCP tools), a 2B model often fails to load the write tool it needs. This matters for:
  - **training data:** recovery from "I need a tool I haven't loaded" is a skill the student needs if deployment keeps `defer`;
  - **student profiles (Phase 4):** whether a profile uses `defer` is a real choice that changes the success rate. *To decide.*
- Results are wrapped as `{"status":200,"body":"…"}`. That is McpPlugin's own result format (`flattenMcpResponse`), and so matches deployment.

---

## 5. How deferred tools work (checked in the code)

The SDK side is in `node_modules/@qvac/inference/dist/utils/tools/defer.js`; the harness side in `lib/capabilities/sdk-tool.ts`.

**What the model is sent with `defer: true`:**
- **One callable tool, `tool_search`.** The 5 to-do tools are *not* in the tool list.
- Their **names and descriptions** are written into `tool_search`'s **description** as plain text (the "catalog"):
  ```
  Find tools by capability and load their full definitions into the conversation. The tools
  below are registered but their parameter schemas are not here yet — search for one by
  capability or by exact name, then call it on your next step.

  Available tools:
  [todo]
  - todo__list_tasks: List tasks, optionally filtered. ...
  - todo__complete_task: Mark one task as done. ...
  ...
  ```
- No parameter schemas are sent. The SDK puts the catalog in description text on purpose, so the model can't call a tool whose parameters it hasn't seen.
- `todo__` = the MCP server name + `__`, added by McpPlugin so tools from different servers can't clash. `[todo]` is the group heading.

**`tool_search`'s parameters:**
- `query`: an exact tool name (e.g. `"todo__complete_task"`) or a capability word (e.g. `"complete"`). Words are scored against names (+50), descriptions (+10) and groups (+5).
- `limit`: the maximum number of **tool definitions** to load (default 3, max 8). It has nothing to do with tasks.
- An exact name match loads **only that tool**, whatever the limit.
- Matches scoring under half of the best one are dropped. One search loads at most 8 KB of definitions, but always at least the top match.

**The result:** `{"tool_search": {"query", "loaded", "already_loaded", "hint"?}}`
- `tool_search` (the outer key): marks this as a search result. On every turn the SDK scans the history for these to work out which tools are loaded, so no state is kept anywhere else.
- `query`: the search, echoed back.
- `loaded`: tools **newly** loaded. From the next turn on, their full definitions are added to the tool list.
- `already_loaded`: matches that an earlier search had already loaded. This means "just call it".
- `hint`: only when nothing matched: "No tool matched. Search again with a different capability word, or answer without a tool."
- The definition itself isn't in the result; it shows up in the tool list on the next turn.

**Tools sent on each turn:** always-loaded tools + `tool_search` (with the catalog) + every tool loaded so far. Each new tool costs two steps: search, then call.

**Calling a tool that isn't loaded yet:** the call doesn't match a declared tool. The harness answers with an error (`lib/capabilities/completion-engine/actors/resolving.ts:163`): "Load todo__complete_task first: call tool_search with the tool's name, then call the tool." A call the harness *does* accept loads the tool as a one-tool search would (`loadTurns`), so a retry sees it. **Not yet seen in our runs:** the model has never tried a direct call.

---

## 6. Deferred run 4, read by hand (with thinking shown)

The experiment now prints the model's reasoning as dimmed `[think]` lines. The blank stretches in earlier logs were this hidden thinking.

| Turn | Tools the model had | What it did |
|---|---|---|
| 1 | `tool_search` | `tool_search {"query":"todo__list_tasks","limit":8}` → `loaded: ["todo__list_tasks"]` |
| 2 | + `list_tasks` | `list_tasks {"list":"Home"}`. Thinking: "the overdue tasks are IDs 5 and 6. I need to call todo__complete_task for each of these." **Correct.** |
| 3 | same | Didn't search for `complete_task`. Called `list_tasks {"list":"Home","done":true}`, using the **filter** as if it were an action. |
| end | | Thinking: "I've ... marked them as done by calling the todo__list_tasks tool with the done=true filter." Told the user 5 and 6 were done. |

- **Verifier:** FAIL, `done_now: [3, 7, 13]` (only the seed's done tasks), so nothing changed.
- **The failure:** the plan was right; it skipped the second `tool_search`, reused the one loaded tool, and then reported success it didn't have.
- **For training data:** "I need a tool I haven't loaded → search for it" is a concrete skill to teach if deployment keeps `defer`. The verifier caught the false success claim, which is why it reads the database and not the model's answer.

---

## 7. Reading an experiment log

Printed by `show()` in `experiments/02-todo-mcp.ts`.

| Line | Meaning |
|---|---|
| `tools: todo__list_tasks (deferred), ...` | Printed by our script before the run: the 5 tools from the MCP server. **The model does not see this line.** `(deferred)` = only name and description, inside `tool_search`. |
| `[think] ...` (dimmed) | The model's reasoning. Not shown to the end user. |
| plain text | The model's answer to the user. |
| `[tool-call] name {args}` | The tool and arguments the model chose. |
| `[approve] name {args} -> yes` | The harness asked our `approve` function; the runner allows every call. |
| `[tool-result] name -> {...}` | What came back. MCP results are wrapped as `{"status":200,"body":"..."}` (McpPlugin's format). |
| `[metrics]` | Token count, duration, tokens per second. |
| `verifier: PASS/FAIL {details}` + `- reason` lines | Printed automatically at the end by calling `/verify`. |
| `N tool calls, T s` | Totals for the run. |

- The `...` cut at 200 characters in `[tool-result]` is **only our log** (`.slice(0, 200)` in `show()`). The model got the whole result.

---

## 8. How tool results are trimmed in the harness

- **MCP and HTTP bodies:** limited to `responseRoomChars = floor((ctxSize − cacheTokens) / 2)` characters (`lib/context-window.ts`), i.e. half the context window that's still free.
  - Never below 2048 characters (`RESPONSE_FLOOR_CHARS`, `lib/tools/http-request/truncate-response.ts`).
  - Before anything has been measured: `max(8192, ctxSize / 4)`.
  - One budget is shared by all the calls in a round.
  - JSON is cut node by node, so what's left is still valid JSON.
- **Any tool result:** above `TOOL_RESULT_MAX_CHARS = 65_536` (`lib/capabilities/tool-turns/result-turn.ts`), long strings are cut.
- So trimming depends on the **model's context window** and how full it is; it's not a fixed size.
- The untrimmed result stays in the `tool-result` event, so a recorder can keep both.
- To-do results are tiny, so none of this applied in Experiment 02. It will matter for bigger apps and for student profiles with small windows (Phase 4).

---

## 9. Verify and reset in practice

- **In a run:** the experiment calls `/reset` first and `/verify` last, by itself. The verdict is the last lines of the output.
- **Inside `/verify`:**
  1. it loads `tasks/<env>/<id>/verifier.py` fresh on every call, so edits need no restart;
  2. it opens a **read-only** DB connection;
  3. it calls `verify(world)` (§10).

  The verifier compares the seed snapshot (schema `sims_seed`, taken at reset) with the live tables.
- **`/reset`:** truncates every table in the `public` schema (`RESTART IDENTITY CASCADE`) and runs `seed.sql` again. The activity log is wiped too.
- **By hand:** open `http://localhost:9100/docs` (the control service's Swagger UI), click **Authorize**, and paste `SIMS_CONTROL_TOKEN` from `envs/todo/.env`. `/health` needs no token.
- **Watch out:** `/verify` checks whatever is in the DB **now**. To judge a run, verify it **before** the next `/reset`. (On 2026-12-03 a manual verify and reset wiped the state of a successful run before it was looked at.)
- The model never reaches port 9100: it has only the MCP tools (8100) and doesn't have the token.

---

## 10. The verifier structure: no side effects, by construction

Built 2026-12-03, so every future verifier checks for side effects without its author writing that check.

**The problem with the first verifier:**
- it wrote its own "nothing else changed" code;
- it used a fixed column list, so a new column would have been silently ignored;
- only `tasks` had a seed copy (`seed_tasks`);
- its gates were hand-written pytest code.

**Now:**

| Part | Where | What |
|---|---|---|
| Seed snapshot | control `/reset` → `take_snapshot` | After seeding, every `public` table is copied into schema `sims_seed`, in the same transaction. Generic, replaces `seed_tasks`. `/verify` returns 409 if there is no snapshot yet (first boot). |
| What isn't compared | `envs/<env>/verify.toml` | Per environment: `skip_tables` (the activity log), `skip_columns` (timestamps the backend sets), and where the activity log is. **Everything else is compared.** |
| Shared check | `src/sims/verify/` (stdlib only, mounted into control at `/srv/sims/verify`) | `world.check(expected)` diffs every table and column with the snapshot. **missing** = an expected change didn't happen; **unexpected** = any other change; **setup error** = the task's expectation is wrong (already true in the seed, names a skipped column, no such row). Rows matched by primary key, read from the Postgres catalog. |
| Expected changes | `Change(table, key, **values)`, `Created(table, **values)`, `Deleted(table, key)` | A `Change` also fails if *other* columns of that row changed. |
| Warnings | `[activity]` in verify.toml | Rows written to but ending as seeded: listed under `warnings`, the run still passes (**decided: end state only**). |
| Enforcement | control `/verify` | A verifier is `verify(world)` and must return `world.check(...)`. Anything else → 500 "must return world.check(...)". Checked with a throwaway verifier that returned a dict. |
| Gates | `tasks/<env>/<id>/gates.json` + `tests/test_task_gates.py` | Correct cases (must pass, optional `expect_warning`) and near misses (must fail, optional `expect_reason`), as API steps. The runner also checks that the start state fails and that every task has a `gates.json`. |

**todo/001 now:** about 20 lines. It works out the targets from `world.seed("tasks")` (strict `<` today) and returns `world.check([Change("tasks", t, done=True) for t in targets])`. Gates: 3 correct (5+6; 5+6+7; edit 9 and change it back → passes with a warning) and 7 near misses (the old 6, plus "moves a target to another list").

**Why it holds for future tasks:** the side-effect logic exists in one place and has 22 unit tests on plain data (`tests/test_verify_lib.py`). These cover a change in any column of any table, including a table and a column the task never mentions; created and deleted rows; skips; missing changes; extra columns on an expected row; setup errors; and warnings.

**Parallel runs:** comparing with the seed only works if no other attempt writes to the same database. Rule (docs/03 principles): **one isolated environment per attempt** (one Compose project; later possibly one database per attempt, copied from a template).

**Checks run:** 22 unit + 12 gate cases + 18 env tests = 52 passed (`uv run pytest tests envs/todo/tests`).

---

## 11. Open items

- **You:** review and sign off on `tasks/todo/001/verifier.py`. Optionally try the MCP Inspector by hand (`envs/todo/README.md`).
- Check what happens when a model calls a deferred tool directly without searching first (§5). One scripted run is enough.
- Defer or not in student-shaped runs (Phase 4 profiles), given §4.
- Maybe propose an opt-in to Tether ("allow these private MCP servers for a host"), with this experiment as evidence, so the bridge can be removed.
- Phase 2: the trajectory format and recorder, `runner-ts/` (move the bridge there), the full task format, and gate rules.
