# Phase 2.5 implementation: the Foundry UI

**Status: ⏸ deferred (2026-12-09).** We stay with the CLI for now (`foundry run`, `foundry show`). Nothing of
this phase is built: 2.5.1 was built and then removed the same day. Resume only when the owner says so.

**What this is:** the zoomed-in plan for Phase 2.5 of `docs/03-trajectory-framework-plan.md`, split into sub-phases
(2.5.1 to 2.5.6) that are built and closed one after another. (Phase 2 also had a sub-phase called "2.5", the
runner container; the three-part numbers keep this phase's apart.)

**Lifetime:** kept while the phase is deferred. If it is resumed and every sub-phase closes, the lasting facts
move into `docs/00-project-overview.md` and `docs/03-trajectory-framework-plan.md` (sub-phase 2.5.6) and this file
is deleted; it is also deleted if the phase is dropped. Nothing else should link to it for the long term.

**Started:** 2026-12-09. Background: until now Foundry works only in a terminal (`foundry run`, `foundry show`).
Phase 3 needs 200 attempts, pass rates and 20 trajectories read by hand, so the HTML reader carried into Phase 3
is built first, as its own phase, and grows into a small Foundry UI.

---

## How to use this document

**For you:** read *Where we end up* for the picture, then the status table. Each sub-phase says what gets built,
why, and the check that closes it. Claude closes a sub-phase once its check passes; checks that say "you" need you.

**For Claude:**
- While the phase is deferred, start no sub-phase unless the owner resumes it.
- Work on one sub-phase at a time, in order, unless the owner says otherwise. Do not start the next one before the
  current one's check passes and it is closed. Stop for the owner on *Decide first* items and on checks done by hand.
- Before starting a sub-phase, re-read it here and settle its *Decide first* items with the owner.
- When a sub-phase closes, update its status in the table and in its heading, and write the outcome in its
  *Result* line (what was built, what changed from the plan). Record changes of plan in the change log at the end.
- Working style is build-and-explain (`docs/02-learning-mode-agreement.md`).
- Git is read-only (`CLAUDE.md`): leave changes in the working tree and list the changed files.

Status marks: ⬜ not started · 🔄 in progress · ✅ closed · ⏸ on hold

---

## Status

| Sub-phase | What | Status |
|---|---|---|
| 2.5.1 | API over the reader (read-only), `uv run foundry ui` | ⬜ |
| 2.5.2 | Frontend: attempt list and reader | ⬜ |
| 2.5.3 | Live view of a running attempt | ⬜ |
| 2.5.4 | Start runs from the UI | ⬜ |
| 2.5.5 | Hand-review notes | ⬜ |
| 2.5.6 | Docs, setup, close Phase 2.5 | ⬜ |

**Phase 2.5 is done when:**
- you read a finished attempt in the UI and find nothing missing next to `foundry show`;
- you watch, live, a run you started from the UI;
- you save hand reviews, and `foundry show` prints them too;
- all tests pass (Python, the UI's build, the runner's).

---

## Where we end up

```
uv run foundry ui [--port 8700] [--no-open]     on the Mac, like `foundry run`; binds 127.0.0.1 only
  src/foundry/ui/        FastAPI app, part of Foundry control (Python)
    app.py               routes; serves foundry/ui/dist at /
    serialize.py         Trajectory -> JSON
    attempts.py          the runs/ folder: rows, status
    jobs.py              runs started from the UI (one `foundry run` child process each)
    review.py            runs/<id>/review.json
  foundry/ui/            React + TS + Vite + Tailwind, the envs' stack (beside foundry/runner/)
```

- **One parser.** `src/foundry/trajectory.py` already turns the event log into header, setup, steps, end and
  verdict, with every line in exactly one part. The UI sends that as JSON. Python decides *what* an attempt
  contains; React decides only *how it looks*.
- **One way to run.** The UI starts attempts by running `foundry run` as a child process. Labels, files and exit
  codes are the same as from the terminal.
- **The log stays untouched.** A hand review is its own file next to the log, tied to the log by its line count and
  hash.
- **On the host, not in a container.** The UI needs `runs/` and Docker (to start runs), as `foundry run` does.

### API

| Route | Does |
|---|---|
| `GET /api/attempts` | One row per `runs/<id>/` with an `events.jsonl`: task, model choice, window, label, status, started, duration, tool calls, tokens, review. From `attempt.json` when it exists, else `events.summary()` over the log so far. Folders from before the event log are only counted. |
| `GET /api/attempts/{id}` | The trajectory as JSON, plus its status. |
| `GET /api/attempts/{id}/events` | `events.jsonl` exactly as recorded. |
| `GET /api/options` | Tasks, model entries of `config/runner.json`, whether `--host` is possible (and why not). |
| `POST /api/runs` | `{task, model, host, timeout}` → `{job, attemptId}`. |
| `GET /api/jobs/{job}` | The child's console output, and its exit code once done. |
| `PUT /api/attempts/{id}/review` | Saves the hand review; refused while the attempt runs. |

Frontend types are generated from FastAPI's OpenAPI (`openapi-typescript` + `openapi-fetch`), as in
`envs/todo/frontend`.

---

## 2.5.1 API over the reader ⬜

**Builds:**
- `pyproject.toml`: `fastapi` and `uvicorn[standard]`, at the versions `envs/todo/backend/requirements.txt` uses.
- `src/foundry/ui/serialize.py`: the steps become `{type: "turn" | "tool" | "note", ...fields, seqs}`, the
  sections lists of seqs. The response also carries `events` (each line), `raw` (seq → the line as written),
  `summary`, `problems`, `system_prompt`, `prompt_seen`, `final_answer`, `no_answer`. Logs are small (todo/001
  is about 60 lines), so one response holds all of it.
- `src/foundry/ui/attempts.py`: the list rows; `app.py`: the read-only routes; `foundry ui` in
  `src/foundry/cli.py`.
- Attempt ids must match the id pattern and resolve inside `runs/`.

**Check:** `tests/test_ui_api.py` (FastAPI's TestClient over `tests/fixtures/events/*`):
- every log line's seq is in exactly one section or step;
- the list rows match `attempt.json`;
- an unknown id, or one that escapes `runs/`, gives 404.

**Result:**

**Notes from the first try (built and removed 2026-12-09):** keep the id pattern next to `attempt_id()`; use
Pydantic response models so the OpenAPI schema is typed (steps told apart by `type`); the list is `{attempts,
older}` with a `problem` field on rows; a log that cannot be read yet gives 422 until 2.5.3.

## 2.5.2 Frontend: attempt list and reader ⬜

**Builds:**
- `foundry/ui/`: a Vite app with the envs' versions. `npm run build` writes `foundry/ui/dist`, which FastAPI
  serves; in dev, Vite proxies `/api`. `node_modules/` and `dist/` go in `.gitignore`. A small hash router
  (`#/`, `#/a/<id>`), with no router library.
- **List:** newest first; filters for task, model, label, status, reviewed; the label as a coloured badge.
- **Reader**, in `foundry show`'s order:
  - a header card: task and hash, model / remote / window, date, harness and SIMS commits with dirty and
    off-pin warnings, image, duration, whether the log is valid;
  - Setup, folded: env health, runner, MCP, the tools offered (open for the definitions), the system prompt
    (open for the full text);
  - the prompt as the model saw it;
  - Steps as a numbered timeline: model turns (tokens, tries and errors, thinking, text, calls), tool calls
    (args, approval, MCP exchanges, the result), and summary, error and other notes;
  - End; the final answer, or why there is none; the verdict (reasons, warnings, a table of changes).
- Toggles replace the CLI flags: **thinking** shows or hides the model's thinking; **raw** shows each part's log
  lines as recorded.
- `show.py`'s formatting helpers (`_turn_tokens`, `_exchanges`, `_result`, `_changes`, `_health`) get TS
  equivalents in one `format.ts`. Only how things look is copied; nothing is parsed twice.

**Check:** `npm run build` (tsc + vite) is clean. **You** open the three fixture attempts and two real ones next
to `foundry show --thinking --setup` and find the same content.

**Result:**

## 2.5.3 Live view ⬜

**Builds:**
- `events.read_events(path, partial_tail=True)`: while a log is being written, its last line can be cut off.
  With the flag, a last line that doesn't parse and has no newline after it is dropped. Only the UI uses it; the
  default doesn't change.
- An attempt's status:
  - **finished**: the log has a `control/label` line;
  - **running**: no label yet, and it is inside its own time limit (`runner-start`'s `timeoutS` plus a margin),
    or a UI job for it is still alive;
  - **unfinished**: anything else, such as an abandoned run.
- While an attempt runs, schema validation is skipped (the reader says "checked when finished").
- The reader polls once a second until the attempt is finished. New steps appear and the page scrolls with them.
  A running attempt links to the env's own page (todo: `http://localhost:3100`).

**Check:** a unit test for the cut-off last line. Then **you** start `foundry run todo/001` in a terminal and
watch the UI fill in, step by step, until the label appears.

**Result:**

## 2.5.4 Start runs from the UI ⬜

**Builds:**
- `jobs.py` runs `sys.executable -m foundry run <task> --model <m> [--host] --timeout <s>` from the SIMS root,
  with the server's environment. It reads the child's output until control's `id: <attempt>` line to learn the
  attempt, and keeps the rest as the job's console output.
- One running UI job per env (the env's stack is shared): a second start gets 409. Parallel stacks are Phase 3.
  A terminal run on the same stack is not detected; the form warns when the list shows an attempt running on
  that env.
- `--host` is offered only when `attempt.check_node` passes (start `foundry ui` after `nvm use`). Otherwise the
  box is greyed out with the reason.
- Write safety:
  - POST and PUT need `Content-Type: application/json` and an `X-Foundry-UI` header;
  - CORS is off, so another web page in your browser cannot start runs;
  - the server binds 127.0.0.1 only.
- A "New run" panel on the list: a task, a model, the host box and a timeout. After a start it opens the
  attempt's live view, with the job's console output below it.
- No Stop button. Cancelling before verify is Phase 3's rule, built with batch time limits.

**Check:** tests with a fake child (the id line is read; a second start on the same env is refused). Then a
real `todo/001` on `glm-5.3-flash` started from the UI gets the same label and the same files as one from the
terminal.

**Result:**

## 2.5.5 Hand-review notes ⬜

**Builds:**
- `runs/<id>/review.json`:
  `{v: 1, attemptId, verdict: "good" | "bad" | "unsure", note, tags: [], reviewedAt, logLines, logSha256}`.
- The reader gets a review panel (verdict, note, save). The list gets a "reviewed" column, a filter, and a count
  of reviewed attempts toward Phase 3's 20.
- `foundry show` prints the review at the end, when there is one, so both readers say the same things.
- Noted for Phase 7, not built now: the SFT export can filter on reviews.

**Check:** API tests (save and read back; refused while running; an unknown verdict gives 422), a `test_show`
case for the review, and **you** review 3 attempts in the UI.

**Result:**

## 2.5.6 Docs, setup, close Phase 2.5 ⬜

**Builds:**
- `scripts/setup-harness.sh` builds the UI (`npm ci && npm run build` in `foundry/ui`).
- `docs/00-project-overview.md`: words, §10 (reading an attempt in the UI), §12 (map), §13 (`uv run foundry ui`).
- `docs/03`: Phase 2.5 done, with what it built; a change-log line.
- `CLAUDE.md`'s code layout: `foundry/ui/` and `src/foundry/ui/`.
- This file is deleted.

**Check:** the *Phase 2.5 is done when* list above, all ticked.

**Result:**

---

## Out of scope

- Batch views, pass rates per task × model, comparing attempts (Phase 3).
- Stopping a run; several runs at once (Phase 3).
- Sign-in: the server is local-only.

## Change log

| Date | Change |
|---|---|
| 2026-12-09 | First version, from the plan agreed with you: list + reader, live view, runs from the UI, hand reviews; FastAPI + React/Vite; its own phase before Phase 3 |
| 2026-12-09 | 2.5.1 built, then removed: Phase 2.5 deferred by you, to stay with the CLI. The plan is kept; notes from the first try are under 2.5.1 |
