# 04 — MCP bridge hardening sheet

A working sheet. Every problem the runner-side MCP bridge can cause, why it happens, what it does to
our data, the ways to fix it, and the fix we picked. Update the **Status** column and the item's
**Done when** checklist as work lands. Add new findings at the end with the next free number.

- **Bridge code today:** [runner-ts/bridge.ts](../runner-ts/bridge.ts), with [wire.ts](../runner-ts/wire.ts) (B2),
  [provenance.ts](../runner-ts/provenance.ts) (B3), [control.ts](../runner-ts/control.ts) and [infra.ts](../runner-ts/infra.ts) (B1);
  tests in [runner-ts/test/](../runner-ts/test/). Used by [experiments/02-todo-mcp.ts](../experiments/02-todo-mcp.ts)
  (moved out of the experiment on 2026-12-03, with B1).
- **Each attempt writes** `runs/<attempt>/attempt.json` (label, reasons, verdict, health, bridge report, tool definitions,
  harness pin) and `runs/<attempt>/wire.jsonl` (every HTTP exchange with the MCP server).
- **Line references** into the harness are at the pin below. References into `runner-ts/` and the experiment were
  updated on 2026-12-03 after B3; older ones may drift as the code moves.
- **Why a bridge exists:** see `notes/notes03.md` §2 and the decision of 2026-12-03 in `docs/03`.
- **Harness pin reviewed:** `vendor/qvac-harness` at `9d7193c8`.
- **Method:** the sheet started as code reading only (2026-12-03). Items marked done have tests and were checked
  with the real model against the `todo` env (see each item's *Implemented* part). Open items are still from code
  reading and have not been reproduced; each one says how to reproduce it.

## What "the bridge creates an issue" means

The bridge never lets the model reach anything except the env's MCP endpoint, so the risk is not a
break-in. The risk is bad training data, in three ways:

1. **Wrong label.** A run is marked FAIL (or PASS) for a reason that has nothing to do with the model.
2. **Contaminated run.** A run starts from, or is judged on, a state that another run or a leftover request changed.
3. **Silent drift.** What the model saw is not what it would see in deployment, or not what it saw yesterday, and nothing tells us.

Severity below is about the data: **High** = can mislabel or contaminate runs, **Medium** = drift or
waste that is hard to spot later, **Low** = cosmetic or only in unusual cases.

## Tracker

| # | Issue | Severity | Bites when | Recommended fix | Status |
|---|---|---|---|---|---|
| B1 | Infrastructure failures are recorded as model failures | High | Today | Every attempt labelled PASS / FAIL / INFRA from bridge call outcomes, the env's `sims/infra` marker and health before/after | ☑ Done 2026-12-03 |
| B2 | No per-call record of what went over the wire | High | Today | Bridge writes one JSONL line per HTTP exchange, keyed by `callId` | ☑ Done 2026-12-03: `wire.jsonl` per attempt |
| B3 | Tool definitions are not recorded with each attempt | High | Today | Save the server's listing, the rendered definitions and their hash in every attempt; lock file optional | ☑ Done 2026-12-03 (A); lock not planned |
| B4 | No check that the env is clean and ready before the model starts | Medium | Today | Preflight: health, reset fingerprint equals seed fingerprint, tool listing complete (nothing dropped) | ◐ Partly: health (B1) and a complete tool listing (B3) already stop the start; no seed fingerprint yet |
| B5 | Match with deployment is not proven | Medium | Today | Register the bridge as a harness plugin named `mcp`, plus a parity test | ☐ Open |
| B6 | Machine-specific URL inside tool identity | Low | Today | Stable alias URL in the server config, mapped to the real port inside the bridge | ☐ Open |
| B7 | No lock: two runs can share one env | High | Parallel runs / two terminals | Attempt lease in the control service; later, one env stack per worker | ☐ Open |
| B8 | Cancelling a run does not cancel its in-flight request; a late write can land after the next reset | High | Time limits / batches | Link the run's signal to the fetch, wait for in-flight calls, fence writes by attempt id | ☐ Open |
| B9 | MCP sessions are shared between attempts and never closed | Medium | Long batches; any stateful env | Run env MCP servers stateless | ☐ Open |
| B10 | A retry after HTTP 400 can send a write twice | Low (now) | An env that answers 400 after writing | Comes with B9 (stateless servers skip the retry); add a bridge guard and an env test | ☐ Open |
| B11 | The bridge depends on harness internals | Medium | Every pin bump | Contract test that records which ctx fields `execute` reads, plus the B5 parity test; push for an upstream opt-in | ☐ Open |
| B12 | No response size limit | Low | A runaway response | 100 MB cap in the bridge fetch, same as the harness | ☐ Open |
| B13 | The bridge is experiment code: one env hard-coded, weak checks, always exits 0 | Medium | Phase 2 batch scripts | Move to `runner-ts/` as a per-env module with tests | ◐ Partly: moved to `runner-ts/` with tests, exit codes fixed; `.env` parsing still open |
| R1 | Approvals are always "yes" and not recorded | Medium | Today | Record every approval decision in the trajectory | ☐ Open |
| R2 | Backend outages look like tool errors | Medium | Backend errors | Template rule: structured infra errors from the MCP server | ☑ Done 2026-12-03 (with B1-D) |
| R3 | `exec` would open a side door to the control token | Low (off today) | If `exec` is enabled | Keep `exec` off; assert it in preflight | ☐ Open |
| R4 | Model-side failures are not labelled INFRA unless the run throws | Medium | Gateway or model load problems | Label runs whose harness emits an `error` event of a non-model kind | ☐ Open |

**Done so far (2026-12-03):** B1, B2, B3, R2. Partly: B4, B13.

Suggested order for what is left: **B4 → B9/B10 → B7 → B8 → B5 → B11 → B6 → B12 → B13 (with the Phase 2 move)**,
with R1, R3 and R4 alongside. B4 is next because every other contamination item (B7, B8) relies on it to notice a
dirty start; B9 is next after it because the wire log now makes its test a one-liner.

---

## B1 — Infrastructure failures are recorded as model failures

**What happens.** If the MCP container, the backend or Postgres is down, restarting or slow during a run,
the model gets a tool result that looks like any other error, reacts to it, and the verifier usually says FAIL.
Nothing marks the run as "our env broke".

**How.**
- A failed HTTP exchange inside `sendMcp` becomes a normal tool result:
  `{ error: "request failed: fetch failed", code: "transport" }` or `{ error: "request timed out", code: "timeout" }`
  ([call.ts:166-173](../vendor/qvac-harness/plugins/mcp/call.ts)). The harness hands it to the model.
- If the **backend** fails rather than the MCP server, the bridge sees HTTP 200: the MCP server catches the
  backend error and returns `isError` text (`server.py` `_call`, httpx timeout 10 s). From the bridge's side this
  is indistinguishable from "the model passed a bad task id".
- A failure at setup (`listServerTools`) throws and crashes the run, which is fine: it is loud.

**Impact.**
- Wrong labels: FAIL trajectories that are really infrastructure failures go into the dataset, along with the
  model's reaction to an error it would rarely see in deployment.
- Pass rates per task and per model are skewed by env flakiness, which looks like model weakness.
- Hard to clean up later, because nothing in the saved run says which ones were affected.

**Reproduce.** Fake MCP server (or `docker compose stop backend` mid-run) → the run ends FAIL with no infra flag.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Flag and exclude | Bridge records every transport error, timeout and non-2xx status (B2). Runner marks the attempt `infra_error` and excludes it from data (optionally reruns it). | Model-facing behaviour stays identical to deployment; simple; no guessing | Throws away attempts where the model might have handled a real error well |
| B. Retry inside the bridge | On a transport error, retry before returning to the model | Fewer lost attempts | Hides errors deployment would show; a retry after the server already acted repeats a write; changes behaviour vs. deployment |
| C. Health check before and after | Call control `/health` (already checks DB, backend, MCP) before and after each attempt; flag if either fails | Catches crashes and restarts, including backend failures the bridge sees as HTTP 200 | Misses short blips between checks |
| D. Structured infra errors from the env | MCP server marks backend/transport failures with a fixed marker (e.g. a `structuredContent` flag or a counter the control service exposes) | Catches backend failures exactly | Per-env work (goes in the template, see R2) |
| E. Fault injection as its own task category | Deliberately break things in specific tasks to teach recovery | Useful training signal | Separate project; must not be mixed with accidental failures |

**Recommended: A + C now, D in the env template, E later on purpose.** Never B for writes.
Why: A and C keep the model's experience identical to deployment and only change how we label the run.
C covers the backend case that A cannot see. Recovery behaviour is worth training, but only from failures we
caused on purpose and recorded as such (E).

**Done when.**
- [x] Attempt result has `infra: { ok: boolean, reasons: string[] }` (bridge report) and an attempt label.
- [x] Transport error, timeout and non-2xx MCP status set `ok: false`.
- [x] `/health` before and after; a failure sets `ok: false`.
- [x] Test: fake server drops the connection → attempt flagged, not counted as a model FAIL.
- [x] Test: backend stopped mid-run → attempt flagged (via C or D).

**Implemented (2026-12-03).**
- **D, env:** `envs/todo/mcp/server.py`. `_call` raises `InfraError` for backend unreachable / timeout / 5xx /
  unreadable answer; every tool is `@infra_guarded`, which turns `InfraError` and any unexpected exception into
  `is_error` with the text `Error executing tool <name>` (what the SDK already showed) and
  `_meta["sims/infra"] = { kind, detail }`. Kinds: `backend_unreachable`, `backend_timeout`, `backend_error`, `env_bug`.
  The agent's own mistakes still raise `ToolError` with recovery text and carry no marker. Same block in `envs/_template`.
- **The `sims/infra` key is a contract** between `envs/*/mcp/server.py` and `runner-ts/bridge.ts`. Do not rename one side alone.
- **A, bridge:** `runner-ts/bridge.ts` records each call's HTTP exchanges and classifies it `ok` / `tool_error` / `infra`
  (source `env` from the marker; source `bridge` for `transport`, `timeout`, non-2xx final status, JSON-RPC `error`,
  `protocol`). The expected first-call 400 before a session exists is not flagged. The value returned to the harness is untouched.
- **C, control:** `runner-ts/control.ts` `health()` before the attempt (unhealthy: the model never starts) and after it.
- **Label:** `runner-ts/infra.ts` → `PASS` / `FAIL` / `INFRA`; any infra reason wins over the verdict.
  `experiments/02-todo-mcp.ts` writes `runs/<time>_<task>/attempt.json` and exits `0` / `2` / `3` (`1` = crash).
- **Tests:** `envs/todo/tests/test_mcp_infra.py` (in-process, no stack), the `tools/list` snapshot test in
  `test_mcp.py`, `node --test runner-ts/test/*.test.ts` (fake MCP server).
- **Checked with the real model:** healthy run → `FAIL` from the model's own `update_task` errors (3 `tool_error`, 0 infra, exit 2);
  backend stopped before start → `INFRA`, model never ran; backend stopped mid-run → `INFRA` via the env marker, the model saw
  only `Error executing tool list_tasks`; MCP stopped mid-run → `INFRA` via `transport (ECONNREFUSED)`.
- **Not covered:** a failure between two calls that heals before the after-run health check is invisible unless a call hit it.
  Model-side failures are R4.

---

## B2 — No per-call record of what went over the wire

**What happens.** The only record of a tool call is the harness event stream (`tool-call`, `tool-result`).
We do not keep the exact request sent to the MCP server, the HTTP status, the session id, the timing, or
how many HTTP requests one tool call turned into.

**How.** Before B1, `pinnedFetch` logged nothing. B1 added a per-call summary of each exchange (JSON-RPC method,
HTTP status, time, error) in `attempt.json`, but not the request or response bodies. One tool call can be several HTTP exchanges
(initialize, `notifications/initialized`, retry; see B9/B10).

**Impact.**
- B1, B4, B8 and B10 cannot be detected without it.
- When a verifier result is disputed, we cannot show what the env actually received.
- We cannot spot timing problems (slow env, hung calls) across a batch.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Bridge JSONL log | `pinnedFetch` appends one line per HTTP exchange: attempt id, `callId`, JSON-RPC method, request body, status, response body (capped), session id, start/end time, error | Complete; cheap; under our control | Must cap and redact bodies; one more file per attempt |
| B. Only log tool-result events from the harness | Use what the harness already emits | No new code in the fetch | Misses handshakes, retries, statuses, timing |
| C. Log in the MCP server | Server logs each request | Sees what really arrived | Misses requests that never arrived; per-env work |

**Recommended: A.** It is the only option that sees every exchange, including the ones that failed before
reaching the server. Pass `ctx.callId` from the bridge's `execute` into the fetch so lines join up with harness events.

**Done when.**
- [x] `wire.jsonl` per attempt, one line per exchange, joined to `callId`.
- [x] Bodies capped (e.g. 64 KB) with a `truncated` flag.
- [x] Test: one tool call on a fresh process shows the full handshake sequence.

**Implemented (2026-12-03).**
- **Capture:** the pinned fetch in `runner-ts/bridge.ts` builds one line per exchange as it finishes, setup included, and
  hands it to `BridgeOptions.wire` (the bridge itself does not touch the disk). `runner-ts/wire.ts` `jsonlWriter` appends
  it to `runs/<attempt>/wire.jsonl` straight away, so a crash keeps every line up to the crash.
- **Line (`v: 1`):** `attempt`, `seq`, `phase` (`setup` / `call`), `callId`, `tool`, `method`, `startedAt`, `endedAt`, `ms`,
  `request { headers, body, bytes, truncated }`, `response { status, headers, body, bytes, truncated }` or `null` when no
  answer arrived, `error`. Bodies are the raw text (SSE framing kept), cut at 64 KiB on a character boundary
  (`wireBodyLimit`); `bytes` is the full size. Only `content-type`, `accept`, `mcp-session-id`, `mcp-protocol-version` are
  kept; `authorization` and cookies are written as `[redacted]` (none are sent today).
- **Join:** each `Exchange` in `attempt.json` (`bridge.setup`, `bridge.calls[].exchanges`) carries the same `seq` as its
  wire line; `callId` joins a line to the harness's `tool-call` event. `attempt.json` also names its `attemptId` and `wire` file.
- **A failed write** never reaches the model; it becomes an infra reason `bridge wire: <error>`, so the attempt is `INFRA`
  (an attempt we cannot audit is not data).
- **Tests:** `runner-ts/test/bridge.test.ts` (handshake sequence with session ids, `seq` join, cap, dropped connection,
  timeout, header redaction, failed write) and `runner-ts/test/wire.test.ts`.
- **Checked with the real model:** 13 lines for 7 bridge calls: setup (3), the first call's handshake (4), then one line per
  call. The model's 8th tool call was `tool_search`, which the harness answers itself and never reaches the bridge.
  The log also showed something new, recorded under B9: the server's 400 answer opens a session of its own.
- **Not covered:** traffic to the control service (`/health`, `/reset`, `/verify`) is not MCP traffic and is not in this log.

---

## B3 — Tool definitions are not recorded with each attempt

**What happens.** An attempt does not save the tool definitions the model saw. When we build training data later
(Phase 2), the only place to get them from is the env's `server.py` as it is on that day. If a tool changed in between,
older trajectories get paired with the new definitions.

**Example.** On day 1 `update_task` takes `task_id` and `done`, and the model calls it with those two. On day 5 a
required `list` parameter is added. Built on day 6, the day-1 example says: "the tool requires `task_id`, `done` and
`list`; the model called it with `task_id` and `done`". The model never saw that combination, and the example teaches
the student that leaving out a required parameter is right. The label and the model's calls were correct; only the
definitions next to them are wrong. Old data does not "fail" in any visible way: training never runs the env.

**How.**
- The model does not see the raw MCP schema. The harness renders each tool (`toSdkTool`,
  [sdk-tool.ts:155](../vendor/qvac-harness/lib/capabilities/sdk-tool.ts), public via `index.ts`): it adds a required
  `intent` parameter to tools that ask for approval, keeps only type, description and enum per property and spells the
  rest out in words, and marks deferred tools (`deferLoading`, `group`). So `server.py` alone does not tell us what
  the model saw; the rendered form also depends on the harness pin.
- Since B2 the raw `tools/list` bytes are in each attempt's `wire.jsonl`, but nothing reads them, and the rendered
  form is not saved anywhere.
- The only check is the tool count (`expectedTools`, [bridge.ts](../runner-ts/bridge.ts)): any change that keeps the
  count passes.
- McpPlugin silently drops a tool whose listing does not parse
  ([server.ts:122-127](../vendor/qvac-harness/plugins/mcp/server.ts)); with one tool added and one dropped, the count still matches.
- Each shaped tool carries a `policyVersion` hash of url + name + parameters, but nothing compares it, and
  the description is not part of it.

**Impact.**
- Mismatched training examples for every trajectory recorded before a tool change, with nothing to show which ones.
- Pass rates compared across a change mix two tool sets; a description edit (which changes model behaviour a lot)
  is invisible after the fact.
- Mixing trajectories from different tool versions is **not** a problem in itself, as long as each one carries its own
  definitions. Whether to keep old-version data is then a deliberate choice, made by filtering on the hash.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Record per attempt | The bridge keeps the server's listing as sent and the rendered definitions (`toSdkTool` output), hashes the rendered list, and fails setup if the harness dropped a listed tool. The attempt record stores all three and the harness pin. | Every example can be built from what the model really saw; data can be grouped or filtered by tool set; no friction when changing tools | Does not stop an unnoticed edit, only records it |
| B. Lock file per env | `envs/<env>/tools.lock.json`; the bridge refuses to run when the live listing differs; a script regenerates it | Catches edits nobody meant to make | One more step on every intended change; does not by itself make old data usable |
| C. Name list check | Compare names only | Trivial | Misses description and schema changes |

**Recommended: A.** Decided 2026-12-03: recording is what keeps the dataset correct. B is optional and not
planned; add it later only if unnoticed edits become a real problem. C, no.

**Done when.**
- [x] Attempt record has the server's listing, the rendered definitions, `toolsHash` and the harness pin.
- [x] Setup fails, naming the tool, when the harness drops a listed tool.
- [x] Test: the rendered definitions are the harness's form (`intent` parameter, `deferLoading`).
- [x] Test: same tools on two ports → same hash; one changed description → different hash.

**Implemented (2026-12-03).**
- **Bridge** (`runner-ts/bridge.ts`): during setup the pinned fetch keeps the `tools` entries of every `tools/list`
  page. After shaping, `report().tools` holds `server` (those entries as sent), `rendered` (`toSdkTool` of each tool
  handed to the harness) and `hash` (`sha256:` over the rendered list, keys sorted). Setup fails with
  `BridgeSetupError` naming any listed tool the harness dropped.
- **Harness pin** (`runner-ts/provenance.ts`): `harnessPin()` → `{ commit, dirty }` of `vendor/qvac-harness`, `null` if git
  cannot tell.
- **Attempt record:** `attempt.json` has top-level `toolsHash` and `harness`; the full lists are in `bridge.tools`.
  Group runs with `jq -r .toolsHash runs/*/attempt.json | sort | uniq -c`.
- **Tests:** `runner-ts/test/bridge.test.ts` (rendered form, server listing, hash across ports and after a description
  edit, dropped tool) and `runner-ts/test/provenance.test.ts`.
- **Checked with the real model:** two default runs gave the same hash; a `DEFER=0` run gave a different one, which is
  right, since the model was given different definitions (no `deferLoading`). For `update_task` the server requires
  only `task_id`; the model was told `intent` and `task_id`, which is why the rendered form is the one to keep.
- **Not covered:** which deferred tools had been loaded by `tool_search` at each round; that follows from the
  conversation, which Phase 2's trajectory recorder will save. The recorder must carry these fields forward.

---

## B4 — No check that the env is clean and ready before the model starts

**What happens.** The runner calls `/reset` and starts the model. It does not confirm that the reset
produced the seed state, that all services are up, or that the tool listing is the expected one.

**How.** Health, then `/reset`, then the bridge's `tools()` ([02-todo-mcp.ts:53-55](../experiments/02-todo-mcp.ts)).
Since B1 the env must be healthy, and since B3 `tools()` refuses a listing the harness dropped a tool from; either
failure labels the attempt `INFRA` before the model starts. But `/reset` returning 200 is still taken as proof of a
clean state.

**Impact.** A run that starts from a dirty state (a failed or partial reset, a late write from B8, a second
runner from B7) is recorded as normal. Its label is meaningless.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Seed fingerprint | `/reset` returns a hash of the relevant tables after reset; the runner compares it with the env's known seed hash | Proves the starting state exactly | Control service work; the hash must ignore columns that legitimately vary (timestamps, sequences) |
| B. Health only | Call `/health` before the run | Trivial; already exists | Does not prove the data is clean |
| C. Full preflight | A + B + tool listing complete, nothing dropped (B3) + no active lease held by someone else (B7) + `exec` off (R3) | One place that answers "is this attempt valid to start?" | A little more code |

**Recommended: C.** Every piece is small and each catches a different way an attempt can start wrong.
The preflight result goes into the trajectory metadata.

**Done when.**
- [x] Health before the start (B1).
- [x] Tool listing complete, nothing dropped (B3).
- [ ] `/reset` returns `fingerprint`; runner compares it with `envs/todo/seed.fingerprint`.
- [ ] One preflight step runs these with the B7 and R3 checks, refuses to start on any failure, and stores its result in the attempt record.
- [ ] Test: write a row after reset, before the run → preflight refuses.

---

## B5 — Match with deployment is not proven

**What happens.** We claim the model sees exactly what McpPlugin would show it. The tool shapes match,
but the tools reach the harness by a different path, and nobody has compared the final tool list.

**How.**
- Same as McpPlugin (checked in code): `todo__*` names, descriptions, parameters, `defer: true` + `group`,
  `toolset: 'mcp-call'`, `externalWrite`, and the required `intent` field the harness adds to tools that ask for approval.
- Different: our tools are passed per run as `completion({ tools })`. McpPlugin's tools are plugin tools. Plugin
  tools go through `ruledTools` (policy revision, plugin `read` list) and sit in a different place in the
  run's tool list. Per-run tools are appended after the built-ins
  ([completion-runtime.ts:197-204](../vendor/qvac-harness/lib/residency/completion-runtime.ts)); plugin tools come from
  `[...hostTools, ...exec, ...pluginTools]` ([harness.ts:687](../vendor/qvac-harness/lib/harness.ts)).
- Not checked: whether the rendered tool list and catalog that reach the model are identical in order and text.
  Since B3 each attempt records our side of that comparison (`bridge.tools.rendered`); the McpPlugin side is still missing.

**Impact.** If the order or catalog differs, the student is trained on a prompt layout it will not see
in deployment. That is small but systematic: it affects every trajectory.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Bridge as a harness plugin | A `HarnessPlugin` named `mcp` whose `setup` lists and shapes tools with our pinned fetch (ignoring the plugin context's fetch) and returns them. Pass it in `new Harness({ plugins: [...] })`. Tools without `egress` are left alone by `withFetch`, so our `execute` keeps its pinned fetch. | Tools land exactly where McpPlugin's would and get the same plugin treatment | Tools are listed once per Harness, not per attempt (fine: we open one Harness per attempt, and B3 records the list each time); still uses internals |
| B. Parity test | In a test, build tools both ways against the same fake server: `new McpPlugin(...).setup({ fetch: fake })` and the bridge. Compare `toSdkTools` / `renderedTools` output and, if possible, the full prompt. | Proves the claim and re-proves it on every pin bump | Test uses more internals |
| C. Accept the difference | Document it | No work | Unknown systematic difference in all data |
| D. Upstream opt-in | Ask Tether for "allow these private MCP servers for this host"; then use McpPlugin directly | Removes the bridge and this whole sheet's B5/B11 | Depends on another team; not in our control |

**Recommended: A + B now, D as a proposal.** A removes the known difference in placement, B proves the
result and keeps proving it. D is the real end state; this sheet and the parity test are good evidence for it.

**Done when.**
- [ ] `SimsMcpBridgePlugin` (name `mcp`) replaces per-run `tools`.
- [ ] Parity test passes: same names, order, descriptions, schemas, defer/group, catalog text.
- [ ] Parity test runs on every pin bump (part of B11).

---

## B6 — Machine-specific URL inside tool identity

**What happens.** The server config URL is `http://localhost:<TODO_MCP_PORT>/mcp`. That URL is hashed into each
tool's `policyVersion`, and `localhost` becomes the tool's `resource` label in harness records.

**How.** `serverTool` hashes `server.url` ([server.ts:152-154](../vendor/qvac-harness/plugins/mcp/server.ts)) and sets
`resource: { kind: 'host', label: url.hostname }`. Ports come from each machine's `.env`.

**Impact.**
- The same tool has a different `policyVersion` on machines with different ports, so anything keyed on it
  (paused-run resume, records) differs between machines. B3's `toolsHash` is not affected: it is taken over the
  rendered definitions, which carry no URL.
- Records we export from harness data contain `localhost`, which deployment data never would.
- Not seen by the model as far as checked.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Alias URL | Config uses a fixed alias, e.g. `http://todo.sims.invalid/mcp`. `pinnedFetch` accepts only that exact alias and sends the request to the real `localhost` port. | Same identity on every machine; deployment-like records; the allowlist stays one URL | One more mapping to explain; the `Host` header is still the real one (needed for the server's DNS-rebinding check) |
| B. Fixed ports everywhere | Require the same ports on every machine | No code | Breaks when a port is taken (it already happened: 8080, 5432) |
| C. Strip in the recorder | Recorder removes or rewrites these fields | Keeps runtime as is | `policyVersion` still differs at runtime |

**Recommended: A.** Small, and it makes tool identity a property of the env, not of the machine.

**Done when.**
- [ ] Alias in config; real URL only inside the bridge.
- [ ] `policyVersion` identical across two port settings (test).

---

## B7 — No lock: two runs can share one env

**What happens.** Nothing stops a second runner (another terminal, a parallel batch worker) from using the
same env at the same time.

**How.** The control service accepts `/reset` and `/verify` from anyone holding the token. The MCP server
accepts calls from anyone. All agent writes are logged with actor `agent`, so two runs' writes cannot be told apart.

**Impact.**
- Run 2's `/reset` wipes run 1 mid-run. Run 1's later writes land in run 2's state.
- The verifier for either run judges a mix of both runs' changes and activity log. Labels are wrong both ways (false FAIL and false PASS).
- No trace of it in either trajectory.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Attempt lease in the control service | `POST /lease` returns an attempt id, or 409 if one is active. `/reset`, `/verify` and `/release` require it. The lease expires after a timeout so a crashed runner does not block forever. | Enforced at the env, across processes and machines; cheap | Control API change (in the template, once) |
| B. Runner-side file lock | One lock file per env on the Mac | Trivial | Only protects runners that respect it on the same machine |
| C. One env stack per worker | `docker compose -p todo-w1 ...` with port offsets; the runner owns one stack | Real parallelism | More containers and ports to manage; still wants A inside each stack |
| D. Attempt fencing for writes | The bridge adds an `X-SIMS-Attempt` header (not visible to the model); the MCP server forwards it; the backend refuses writes whose id is not the active lease and logs the id in the activity log | Makes mixing impossible even if something slips; also fixes B8; the activity log names the attempt | Touches MCP server and backend (template work) |

**Recommended: A now, D with it in the template, C when batches need throughput.**
A makes overlapping runs impossible to start. D means a stray write from any source is refused and visible
rather than silently mixed in. C is about speed, not correctness, so it can wait.

**Done when.**
- [ ] `/lease` / `/release` with expiry; `/reset` and `/verify` require the lease.
- [ ] Bridge sends the attempt id header; backend refuses mismatched writes; activity log stores it.
- [ ] Test: second lease while one is active → 409.
- [ ] Test: write with an old attempt id → refused and logged.

---

## B8 — Cancelling a run does not cancel its in-flight request; a late write can land after the next reset

**What happens.** When a run is cancelled (time limit, Ctrl-C handling, batch watchdog), an MCP request that
is already in flight keeps going until it finishes or hits its own 30 s timeout. If the runner moves on
(verifies, resets, starts the next attempt), that request can still change the env.

**How.**
- In the plugin path, the fetch is tied to the run's cancel signal:
  `fetchFor(ctx.signal, ...)` ([registry.ts:321-337](../vendor/qvac-harness/lib/plugins/registry.ts)).
- In the bridge, `sendMcp` uses only its own timeout controller
  ([call.ts:94-95](../vendor/qvac-harness/plugins/mcp/call.ts)); `pinnedFetch` follows that signal, not `ctx.signal`.
- The harness awaits `execute` ([tool-execution.ts:219](../vendor/qvac-harness/lib/capabilities/completion-engine/tool-execution.ts)),
  so a cancelled run can hang for up to 30 s. If code above it stops waiting, the request continues in the background.
- Even a cancelled HTTP request may already have been applied by the server.

**Impact.**
- Late write after `/verify`: the verdict was computed on a state that then changed.
- Late write after the next `/reset`: the next attempt starts dirty (B4 would catch it only if the write lands before preflight).
- Slow cancellation in batches.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Link the run's signal | Bridge `execute` passes `ctx.signal` into `pinnedFetch`, which aborts on either signal (same as the plugin path) | Small; matches deployment; cancels quickly | Does not undo a write the server already applied |
| B. Wait for in-flight calls | Bridge tracks in-flight requests; the runner awaits them all (with a cap) before `/verify`, `/release` or `/reset` | Guarantees the order: no request outlives its attempt | Up to 30 s wait in the worst case |
| C. Fencing | B7-D: writes with a stale attempt id are refused | Holds even if A and B have a bug | Template work (shared with B7) |

**Recommended: A + B now, C with B7.** A and B are small bridge changes; C is the guarantee.

**Done when.**
- [ ] `pinnedFetch` aborts on `ctx.signal`.
- [ ] Runner awaits in-flight bridge calls before verify/release/reset.
- [ ] Test: fake server delays 5 s; cancel at 1 s → request aborted, runner waited, nothing lands after reset.

---

## B9 — MCP sessions are shared between attempts and never closed

**What happens.** The MCP session the bridge opens is reused by every later attempt in the same runner
process, and no session is ever closed.

**How.**
- The session cache is a module-level `Map` keyed by `url|agentId|credentialKey|authHeader`
  ([protocol.ts:184-217](../vendor/qvac-harness/plugins/mcp/protocol.ts)); none of these change between attempts.
- `listServerTools` opens a session at setup but does not cache it, so the first tool call in a new runner
  process gets HTTP 400 ("missing session"), opens a second session, and retries
  ([call.ts:124-141](../vendor/qvac-harness/plugins/mcp/call.ts)).
- Nothing sends the MCP `DELETE` that ends a session. The env's server (`mcp.run(transport="streamable-http")`,
  stateful by default) keeps every session in memory.
- Seen in `wire.jsonl` (2026-12-03, B2): the server's 400 "Missing session ID" answer itself carries a fresh
  `mcp-session-id` that nobody uses. So each runner process leaves three sessions on the server: the setup one, this
  orphan, and the one the calls use.

**Impact.**
- Today: harmless for data, because `server.py` keeps no per-session state. Memory grows slowly over long batches.
- Future envs: any MCP server that keeps state per session (a "current list", a cursor, a cache) leaks state from
  one attempt into the next. That is contamination B4 cannot see, because it is not in the database.
- The first call of a process is slower than the rest and makes extra requests, which distorts timing.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Stateless env MCP servers | Run env servers in the MCP SDK's stateless HTTP mode (`stateless_http=True` in FastMCP; check the name in the `MCPServer` version we pin), with JSON responses. `initialize` returns no session id; McpPlugin's code already handles that case. | Removes the whole class: no shared sessions, no leak, no 400 handshake; also fixes B10 | We no longer exercise session handling (the model never sees it, so data is unaffected) |
| B. Close sessions per attempt | Bridge sends `DELETE` with the session id at attempt end and clears the cache entry (`deleteSession`, internal) | Keeps stateful servers | More internals; must also handle crashes |
| C. Per-attempt session key | Bridge overrides `ctx.agentId` with the attempt id so the cache key changes | Tiny | Misuses a field with other meanings; sessions still never close |
| D. Restart the MCP container in reset | `/reset` restarts it | Kills all sessions | Slow (seconds); fragile |

**Recommended: A, written into the env template as a rule ("env MCP servers are stateless; keep no state
outside the database").** It deletes the problem rather than managing it. Use B only if an env ever truly needs sessions.

**Done when.**
- [ ] `envs/todo/mcp/server.py` runs stateless; `envs/_template` likewise, with the rule in its README.
- [ ] Test: two attempts in one process → no `mcp-session-id` header anywhere in `wire.jsonl` (the log exists since B2).

---

## B10 — A retry after HTTP 400 can send a write twice

**What happens.** When a tool call gets HTTP 400, McpPlugin's code opens a new session and sends the same
`tools/call` again. If the server had already done the write before answering 400, the write happens twice,
and the trajectory shows one call.

**How.** `needsSession(status, cached)` is true for any 400 ([protocol.ts:245-247](../vendor/qvac-harness/plugins/mcp/protocol.ts));
`sendMcp` then retries ([call.ts:124-138](../vendor/qvac-harness/plugins/mcp/call.ts)).

**Impact.** Today, none: our server answers 400 only before doing anything (missing session, bad JSON), and tool
errors come back as 200 with `isError`. A new env, or a framework change, could break that silently. A doubled
`create_task` would make a correct model fail its verifier.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Stateless servers (B9-A) | With no session id, the 400 path finds a stateless server and returns the 400 without retrying | Free with B9 | Depends on B9 |
| B. Env test | Each env's tests check that a tool error never comes back as HTTP 400 | Cheap | Per-env discipline |
| C. Bridge guard | `pinnedFetch` refuses a second identical `tools/call` body within one `execute` and flags the attempt | Holds for any server | Inspects bodies |
| D. Idempotency key | Bridge sends `callId` as a header; backend ignores repeats | Strongest | Backend work in every env |

**Recommended: A + B + C.** A removes the retry, B keeps envs honest, C is a few lines and catches anything
the first two miss. D is not worth it while A holds.

**Done when.**
- [ ] B9 done.
- [ ] Env test: tool error → HTTP 200 + `isError`.
- [ ] Bridge guard + test with a fake server that writes then answers 400 → one write, attempt flagged.

---

## B11 — The bridge depends on harness internals

**What happens.** The bridge imports `listServerTools` and `serverTool` from `plugins/mcp/server.ts`, which is
not public API. A pin bump can change them without breaking our build.

**How.** Our current checks catch an import error, a tool count other than 5, and (since B3) a tool the harness
drops. A shaping change is now *recorded* (the `toolsHash` changes with the harness pin), but nothing fails on it.
Changes the checks miss:
- `execute` starts reading another context field (`ctx.signal`, `ctx.policy`, credentials), which our wrapper does or doesn't pass;
- new fields on the shaped tool (`landedWrite`, a new gate) that behave differently without `egress`;
- a different shaping (description wording, defer rules) that changes what the model sees.

**Impact.** Silent drift after a routine pin bump, in every trajectory from then on.

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Contract test | Shape a tool against a fake server; call `execute` with a `Proxy` context that records every field read; assert the set of fields, the shaped tool's keys and its `toSdkTool` output against a stored snapshot | Any change shows up as a failing test on the bump | One more snapshot to update deliberately |
| B. Parity test (B5-B) | Compare with real McpPlugin output | Catches shaping changes | Not field-level |
| C. Copy the code into SIMS | Vendor the ~150 lines we use | Bumps never break us | Silently diverges from deployment: worse |
| D. Upstream opt-in (B5-D) | Use McpPlugin directly | Removes the dependency | Not in our control |

**Recommended: A + B on every pin bump, and pursue D.** C is the one option that makes drift worse, so no.

**Done when.**
- [ ] Contract test with field-read recording and snapshots.
- [ ] "Bridge tests pass" added to the pin-bump checklist.

---

## B12 — No response size limit

**What happens.** The harness's guarded fetch stops reading at 100 MB (`MAX_RESPONSE_BYTES`,
[guarded-fetch.ts:12](../vendor/qvac-harness/lib/guarded-fetch.ts)). `pinnedFetch` uses Node's `fetch`, which reads everything.

**Impact.** The model still sees a trimmed result (`capResponseBody`), so data is unaffected. A runaway
response only costs runner memory. A server-side bug is the only realistic cause.

**Options.** A. Cap at 100 MB in `pinnedFetch` and flag the attempt (B1). B. Ignore.

**Recommended: A.** A few lines, same limit as deployment, and an oversized response becomes a visible flag.

**Done when.**
- [ ] Cap + flag + test.

---

## B13 — The bridge is experiment code

**What happens.** Everything lives in one experiment script for one env.

**How / impact.**
- `todo` and its 5 tools are hard-coded; a second env needs a copy.
- `readEnv` ignores keys containing digits and does not strip quotes
  ([02-todo-mcp.ts:142-147](../experiments/02-todo-mcp.ts)); a quoted token or `PORT2`-style key breaks silently.
- ~~`process.exit(0)` always~~ Fixed with B1: exit codes `0` / `2` / `3`.
- ~~No tests for the bridge itself~~ Fixed with B1–B3: `node --test runner-ts/test/*.test.ts` (29 tests on 2026-12-03).

**Options.**

| Option | How | Pros | Cons |
|---|---|---|---|
| A. Module in `runner-ts/` | `bridge/` module: per-env config (name, alias URL, expected tools), plugin (B5), pinned fetch with logging (B2), cap (B12), signal (B8), guard (B10); its own tests with a fake MCP server | One place, tested, reused by every env | Some upfront work (planned for Phase 2 anyway) |
| B. Keep patching the script | Fix the small bugs in place | Fast | Every env copies the problems |

**Recommended: A, as part of the Phase 2 move.** Fix the exit code and env parsing (Node's `util.parseEnv`)
immediately, since they are one-liners.

**Done when.**
- [x] `runner-ts/bridge.ts` with tests; experiment imports it (2026-12-03, with B1).
- [x] Non-zero exit on failure: `0` PASS, `2` FAIL, `3` INFRA (B1).
- [ ] `.env` parsed with `util.parseEnv`.
- [ ] Per-env config instead of the hard-coded `todo` and tool count (with the Phase 2 move).

---

## Related issues outside the bridge

These came up while reviewing the bridge. They sit in the runner or the env, but they affect the same data.

### R1 — Approvals are always "yes" and not recorded

The runner's `approve` callback returns `true` for every call ([02-todo-mcp.ts:66-69](../experiments/02-todo-mcp.ts))
and only prints it. In deployment every MCP call asks the user, who may say no.

- **Impact:** trajectories never contain a refused call, and the decision is not in the saved record.
- **Options:** A. record every decision in the trajectory (cheap); B. add tasks where the user refuses some calls,
  as a separate category (later); C. leave it.
- **Recommended:** A now, B when designing task categories. Recording costs nothing and keeps the option open.

### R2 — Backend outages look like tool errors ☑ Done 2026-12-03

**Correction (2026-12-03):** the first version of this item said Python exception text reaches the model. It does not:
mcp 2.3.0 turns an unexpected exception into `Error executing tool <name>` and keeps the exception on the server.
The real problem was the second half: a backend outage or timeout came back as an ordinary tool error. Fixed by B1-D.

- **Impact (before the fix):** infrastructure failures were hidden as tool errors (see B1).
- **Options:** A. template rule: `_call` returns a clean message for user errors and a marked infra error
  (for B1-D) for anything else, and never raises raw exceptions; B. leave it.
- **Recommended:** A, in `envs/_template` and `todo`.

### R3 — `exec` would open a side door to the control token

`new Harness()` gives no `exec` tool by default, and `http_request` / `web_fetch` still refuse localhost, so
today the model cannot reach the control service or the database. If `exec` is ever enabled, commands run on the
Mac without confinement and could read `envs/todo/.env` (the control token) and call `/verify` or `/reset`.

- **Recommended:** preflight (B4) asserts that no `exec` tool is offered; any profile that needs `exec` must
  run it in a sandbox that cannot see the env's `.env`.

---

### R4 — Model-side failures are not labelled INFRA unless the run throws

Found while implementing B1. If the model backend fails (the GPU gateway tunnel is down, a GGUF fails to load), the
harness either throws, which the runner records as `run failed` and labels `INFRA`, or emits an `error` event and ends
the run. The second case is only printed, so the attempt is judged by the verifier and lands as `FAIL`.

- **Options:** A. treat any harness `error` event whose code is not about the model's own output (e.g. context
  overflow) as an infra reason; B. a model health check before the run (one tiny completion); C. leave it.
- **Recommended:** A + B. Needs a short read of the harness's error codes to split "ours" from "the model's".

## Checked and fine (no action)

So nobody re-investigates these:

- **The model cannot redirect the bridge.** It picks a tool and arguments; the URL is fixed in our code, and
  `pinnedFetch` refuses any other address.
- **The bridge's own setup traffic does not touch the data.** `initialize` and `tools/list` never reach the
  backend, so they add nothing to the activity log the verifier reads.
- **The abort wrapper works under Node.** `bare-abort-controller` signals are real `EventTarget`s with `addEventListener`.
- **Redirects are not followed.** McpPlugin sends `redirect: 'manual'`, which Node's `fetch` honours, and
  `sendMcp` turns a redirect into an error.
- **The MCP server's DNS-rebinding check accepts the bridge** (`localhost:*`, `127.0.0.1:*`), and `mcp:*` for a
  runner inside Docker later.
- **Name clashes with built-in tools are not possible**, because every tool is prefixed `todo__`.

## Change log

| Date | Change |
|---|---|
| 2026-12-03 | Sheet created from a code review of the bridge at harness pin `9d7193c8`. |
| 2026-12-03 | B1 done (A + C + D). Bridge moved to `runner-ts/`. R2 corrected and closed; R4 added. B2 and B13 partly done as a side effect. |
| 2026-12-03 | B2 done (A): `wire.jsonl` per attempt, joined to `attempt.json` by `seq`. B9 gained an observation from the first real log. |
| 2026-12-03 | B3 reframed: record the definitions the model saw with every attempt (A); the lock file is optional, not planned. B4 and B6 updated to match. B3 done (A) the same day. |
| 2026-12-03 | Sheet brought up to date after B1–B3: header lists the runner files and attempt outputs; B4 marked partly done (health, tool listing); B5, B11, B13 and R1 text and line references refreshed; suggested order now covers only what is left. |
