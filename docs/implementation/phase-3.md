# Phase 3 implementation: stacks, batches and the first task set

**Status:** in progress. 3.0–3.3 closed (2026-12-10). 3.4 rebuilt into 3.4a–3.4e around worlds and a gate
(2026-12-10, research and design in `notes/notes05.md` §2). D1–D10 and D16–D18 decided, D15 in part; the rest are
open, each with a recommendation. 3.4a and 3.4b closed (2026-12-10), 3.4c and 3.4d closed (2026-12-11); 3.4e in
progress (2026-12-11).

**What this is:** the zoomed-in plan for Phase 3 of `docs/03-trajectory-framework-plan.md`, split into sub-phases
(3.0 to 3.9) that are built and closed one after another.

**Lifetime:** temporary. When every sub-phase is closed, the lasting facts move into `docs/00-project-overview.md`,
`docs/03-trajectory-framework-plan.md` and `notes/notes05.md` (sub-phase 3.9), and this file is deleted. Nothing
else should link to it for the long term.

**Started:** 2026-12-09 (planning). Background: Phase 2 left Foundry able to run one attempt at a time, on one
copy of the to-do app, with one task (todo/001).

---

## Phase 3 in short

Today: one task, one copy of the to-do app, one attempt at a time. Phase 3 ends with:

1. **Stacks.** Several copies of an app run side by side. Each attempt has one copy to itself, reset before it
   starts.
2. **Batches.** One command runs tasks × models × K attempts over those copies, in parallel, and records the batch.
3. **A report.** Pass rates per task and model in the terminal, with the verifier's reasons for each FAIL.
4. **Worlds.** Each app starts from many start states ("worlds"), made ahead of time by a generator the env owns,
   each with its own data, date and time. Every task is checked on every world before use, and runs on the worlds
   it fits. So trajectories don't all start from the same data.
5. **Tasks.** 15–20 tasks: about 10 on the to-do app and about 8 on a second app built in this phase. You sign off
   every verifier.
6. **The run.** One batch of 200 attempts, and 20 of its trajectories read by you.

The engineering in 1–3 is small and well understood; 4 is new, and is built once for the to-do app and then reused
from the template. The long part is 5, because every task needs a verifier that you review and sign off. So the
order is:
- the tools first, tested on todo/001;
- then the to-do app grows, gets its worlds and the gate that checks a task on them;
- then the tasks, each one checked over the worlds and with a few teacher runs before it reaches you;
- then the big run.

Words used in this plan:

| Word | Meaning |
|---|---|
| **Stack** | One running copy of an env: its own Compose project (`todo-s1`, `todo-s2`, ...), with its own database, MCP server, control door and ports. The env's own stack (`todo`, from `envs/todo/.env`) stays yours, for watching and for the gate tests. |
| **Batch** | A planned set of attempts (tasks × models × K) run together and recorded in `batches/<batch>/`. Each attempt is still an ordinary attempt in `runs/<attempt>/`. |
| **Quick batch** | A small batch for one new task (glm-5.3 × 5, glm-5.3-flash × 3), to see how it behaves before you review it. |
| **Pass rate** | PASS out of PASS + FAIL, for one task and one model, shown as a count (4/5). INFRA attempts never count in it. |
| **World** | One start state of an env: every row a reset loads, with the world's own date and time. A file, `envs/<env>/worlds/wNNN.sql`. `w000` is the hand-written one (today's seed); the rest come from the env's generator. |
| **Reference solution** | A short program in the task's `solution.py` that does the task through the same MCP tools the model gets. It must PASS on every world the task uses. |
| **Wrong solution** | A plausible misreading of the prompt, written the same way (`wrong_<trap>` in `solution.py`). Where it FAILs, the world has that trap. |
| **Gate** | The checks a task passes before use: its hand gates on w000, then D16's rules on every world. `foundry gate` runs them and writes the task's `worlds.json`. |

---

## How to use this document

**For you:**
1. Read *Phase 3 in short*.
2. Read *Decisions for you*. Each decision says when it is needed and what I recommend. You can answer them all
   now ("all as recommended except D7 and D11" is enough), or as each sub-phase comes up.
3. The status table shows which sub-phases need you. Each sub-phase says what gets built, why, and the check that
   closes it.

**For Claude:**
- Work on one sub-phase at a time, in order, unless the owner says otherwise. Do not start the next one before the
  current one's check passes and it is closed.
- Close a sub-phase yourself when its check passes. Stop for the owner on:
  - its *Decide first* items;
  - verifier sign-offs and gate rules;
  - checks marked **you**.
- Before starting a sub-phase, re-read it here and make sure its decisions are recorded in the *Decided* column.
- When a sub-phase closes:
  - update its status in the table and in its heading;
  - write the outcome in its *Result* line (what was built, what changed from the plan);
  - record changes of plan in the change log at the end.
- Ask the owner before any batch bigger than a quick batch (more than about 20 attempts on a paid model).
- Working style is build-and-explain (`docs/02-learning-mode-agreement.md`). The owner owns verifiers and gate
  rules.
- Git is read-only (`CLAUDE.md`): leave changes in the working tree and list the changed files.

Status marks: ⬜ not started · 🔄 in progress · ✅ closed · ⏸ on hold

---

## Status

| Sub-phase | What | Size | Needs you | Status |
|---|---|---|---|---|
| 3.0 | Platform line: research what the harness's `platform` setting controls | S | decide D1 (any time before 3.7) | ✅ |
| 3.1 | Stacks: several copies of an env; `foundry run --stack`; one attempt per stack | M | D2, D3 | ✅ |
| 3.2 | Batches: `foundry batch run`, parallel attempts, the batch record, retry, resume | M | D4, D5 | ✅ |
| 3.3 | Report and sample: pass rates per task × model; picking attempts to read | S | — | ✅ |
| 3.4a | The to-do app grows (reopen, tags, subtasks, reminders), gets its own clock; tools frozen | M | D10, D18; look at the page | ✅ |
| 3.4b | Worlds, the mechanics: reset and runs take a world; the stamp shows its day and time | M | — | ✅ |
| 3.4c | Worlds, the generator: 50 worlds from reviewed word lists | M | review the word lists and a few worlds | ✅ |
| 3.4d | The gate: reference and wrong solutions, `foundry gate`, batches spread over worlds | M | — (D16 decided) | ✅ |
| 3.4e | To-do tasks: about 9 new ones, gated over the worlds, each with a quick batch | L | sign off each verifier (D7 decided) | 🔄 |
| 3.5 | Second app, built from the template, with its worlds | L | D11, its task list; look at the app; review its word lists and worlds | ⬜ |
| 3.6 | Second-app tasks: about 8 | L | sign off each verifier | ⬜ |
| 3.7 | The 200-attempt batch, after a pilot | M | D12, D13; the go-ahead | ⬜ |
| 3.8 | Hand review of 20 trajectories | S | read and judge 20 | ⬜ |
| 3.9 | Close Phase 3: docs, notes, delete this file | S | — | ⬜ |

Size is relative: S small, M medium, L large. The L ones are large mostly because of review rounds.

**Phase 3 is done when** (from docs/03, plus what this plan adds):
- 200 attempts have finished as PASS or FAIL (INFRA attempts are retried and not counted);
- `foundry report` gives pass rates per task × model;
- 20 trajectories have been read by you, with your verdicts saved;
- each app has its worlds (w000 and generated ones), and every attempt records the world it ran on;
- 15–20 tasks over two apps pass their gates (D16, over the worlds, each with a fresh `worlds.json`), and you have
  signed off every verifier;
- attempts run in parallel, never two on one stack, and a stopped runner is removed before verify;
- the platform line is decided and in place;
- all tests pass (Python, the runner's, each env's).

---

## Decisions for you

"By" is the sub-phase that cannot start without the decision. Reasons are below the table.

| # | Decision | By | Recommendation | Decided |
|---|---|---|---|---|
| D1 | What training runs say in the harness's "You run on <OS>." line (and whatever else `platform` controls) | 3.7 | Decide after 3.0's write-up | The real host the attempt ran on; harness default kept (2026-12-10) |
| D2 | Reuse a pool of stacks (reset between attempts), or start a fresh stack for every attempt | 3.1 | Reuse | Reuse a pool (2026-12-10) |
| D3 | Stack ports: Docker picks free ones, or fixed ports per stack | 3.1 | Docker picks | Docker picks, on 127.0.0.1 (2026-12-10) |
| D4 | How many attempts run at once by default | 3.2 | 4, then set from the 3.7 pilot | 4, counted over all envs together (`--parallel` is the total); the pilot sets it (2026-12-10) |
| D5 | What a batch does with an INFRA attempt | 3.2 | Retry once; keep both | Retry once; keep both (2026-12-10) |
| D6 | Start states: one shared seed per app, or many | 3.4b | Many generated worlds (notes05 §2) | Many worlds per env, made ahead of time by the env's generator (w000 = today's seed); each task lists the worlds it fits (`worlds.json`); traps are labels, not filters (2026-12-10) |
| D7 | How verifiers match text the model writes (a new task's title, an edited note) | 3.4e | Exact after normalising case, spaces and a trailing full stop | As recommended: `Text(...)` in `sims.verify`, opted into field by field; unmarked fields stay exact (owner, 2026-12-11) |
| D8 | Tasks whose right answer is to change nothing (an impossible request) | 3.4e | Leave them out of Phase 3 | The gate allows them: an untouched world that PASSes is a warning, and the world is used, marked `alreadyDone`; the same for w000's start case. Writing such tasks is for later (owner, 2026-12-11) |
| D9 | The to-do app's MCP tools | 3.4a | Enrich the app first, then freeze its tools | Enrich first (reopen, tags, subtasks, reminders with a time), then freeze; in Phase 3 a missing tool can still be added with your OK, and the list is frozen again; a later task pipeline never adds tools (2026-12-10) |
| D10 | The to-do task list | 3.4a | Claude redrafts Appendix A for the grown app and the worlds | Appendix A as redrafted: todo/002–011, the long one (011) last and allowed to move (2026-12-10) |
| D11 | The second app | 3.5 | Calendar | — |
| D12 | What the 200 attempts are | 3.7 | Every task × (glm-5.3 × 5, glm-5.3-flash × 3, the local student × 3) | — |
| D13 | Run the 200 from a committed tree only | 3.7 | Yes | — |
| D14 | The hand-review sample | 3.8 | 20 attempts: about 14 PASS and 6 FAIL, every task at least once | — |
| D15 | docs/03's two optional items: seed dates relative to "today", and faster resets (a template database) | 3.4b, 3.7 | Dates now, with the worlds; the template database after the pilot | In part: dates relative to the world's today, and today with a time varying per world, built in 3.4b–3.4c (2026-12-10). The template database stays with the 3.7 pilot |
| D16 | Gate rules with worlds | 3.4d | See the reason below | As recommended, with rule 2's refinement (2026-12-10) |
| D17 | Difficulty levels on tasks | 3.4e | None | None: pass rates per task × model take their place (2026-12-10) |
| D18 | The to-do app's data model and tools: tags, subtasks, reminders, the world's clock | 3.4a | Claude proposes them at the start of 3.4a, within the constraints in its *Builds* | As proposed in 3.4a's *Decided (D18)*: 14 tools, one per subtask action; task timestamps stay real time and out of every tool's output (2026-12-10). The page edits everything the tools can (owner, 2026-12-10, replacing "show only") |

**Reasons:**

- **D1:** the line is in every system prompt, and `platform` also decides which skills the harness offers and how
  some tools behave. You asked not to change it before that is fully known. 3.0 finds out; you decide after.
- **D2:** reset already clears every table, reloads the seed and retakes the snapshot that verifiers compare with.
  3.1 adds two rules: one attempt per stack at a time, and the runner removed before verify. With those, nothing
  carries over from one attempt to the next. A fresh stack per attempt would add its start time to every attempt
  (3.1 measures it) and buy no extra isolation. docs/03's principle "attempts never share a database" becomes
  "never at the same time".
- **D3:** with Docker choosing, stack ports can't clash with each other or with anything else on the Mac (the GPU
  tunnel, other projects). `foundry stack ls` prints each stack's page and ports. Everything stays on 127.0.0.1.
- **D4:** 4 is a safe start on a Mac (about 20 app containers plus runners). The pilot in 3.7 measures it.
- **D5:** INFRA says nothing about the model. One retry recovers a passing glitch, and a second INFRA in a row
  points to a real problem to look at. Both attempts stay on disk.
- **D6:** with one seed, every attempt of every task starts from the same data. A student trained on those
  trajectories can learn the data instead of looking it up, and a verifier mistake that this one seed doesn't
  expose can't be caught.
  - Worlds vary what doesn't change a task's meaning: ids, titles, notes, dates, the date and time of "today".
  - They are files made ahead of time, not at run time. They can be read and reviewed, the per-task check runs once
    per task (not per attempt), and every attempt can be repeated on the same world.
  - A world is left out for a task only when it is broken for it (D16). Worlds without traps are realistic and
    stay, labelled.
  - w000 keeps todo/001's answer and gates: growing it (3.4a) must not change them, and its gates are rerun.
  - Research and design: `notes/notes05.md` §2.
- **D7:** today `Created(...)` needs exact values. A model asked to add "Call the plumber" may write "call the
  plumber" or end with a full stop. Fully exact makes such tasks fail for nothing; loose matching ("contains
  plumber") lets wrong answers pass. The recommendation is one named helper in `sims.verify` that a verifier opts
  into, field by field. This is a gate rule, so it is yours.
- **D8:** the gate test required the untouched start state to FAIL. A task whose right answer is "change nothing"
  passes on the start state, so it needed an exception to that rule.
  - Decided (2026-12-11): the gate warns instead of stopping, so already-solved cases can become training data
    later. The world is used, and `worlds.json` and each batch entry mark it `alreadyDone`.
  - A verifier that passes everything is still caught by rule 3 (when the task has wrong solutions) and by the hand
    gates' near misses.
- **D9:** the tools belong to the env, which stays yours; tasks choose among them. A later pipeline that writes
  tasks must never need a new tool, so the app is made complete first: every field can be read and written
  through some tool, and every action in the activity log has one (reopen was missing). Tags, subtasks and
  reminders make more kinds of task possible.
  - Correction to the earlier reason: the runner did not let a task's allowlist choose what the model is offered.
    It required the env's tools to equal the task's (`foundry/runner/bridge.ts`), so a new tool would have made
    every todo/001 attempt INFRA. 3.4a changes the bridge to offer only the allowed tools.
- **D10:** the task list decides which tools the app needs (D18), what w000 must contain for the hand gates, and
  which items the generator must place in the worlds. So it comes first, in 3.4a.
- **D11:**
  - Calendar is the same personal-assistant domain as QVAC's users.
  - It brings new skills: times, durations, free slots, conflicts.
  - Its fields are structured, so verifiers stay exact.
  - With the to-do app it is the natural pair for Phase 5's multi-app tasks.
  - Alternatives: contacts/CRM has similar structure but little time logic; email is close to daily use, but
    message bodies are free text, which is hard to verify.
- **D12:** with 18 tasks this is 90 + 54 + 54 = 198. The teacher's rates show which tasks work. The student's rates
  are the baseline Phase 7 has to beat, and show where training data should help most. Local attempts run one at
  a time on the Mac.
- **D13:** every attempt records the SIMS and harness commits. A dirty tree means the code that ran can't be
  recovered later. The batch warns and asks when either has local changes.
- **D14:** PASS trajectories become training data, so a wrong PASS costs the most. Some FAILs are still read, to
  catch a verifier that is too strict.
- **D15:** with one fixed date, the student could learn "today is Thursday 2026-12-03" just as it could learn the
  seed. Varying it with the worlds costs a small change now (today moves into the world) and saves rewriting
  prompts later. A reset takes under a second today; a template database is worth it only if the pilot shows that
  resets or stack starts take a real share of the time.
- **D16:** the gate rules, yours to decide:
  1. The hand gates (`gates.json`) pass on w000, as today.
  2. On every world a task uses, the reference solution PASSes. The untouched world should FAIL.
     - If it PASSes, the task is already done there: the world is used, marked `alreadyDone`, and the gate warns
       (D8, owner, 2026-12-11; until then this stopped the gate).
     - A world is left out quietly only when every reason the reference FAILs is a `setup error`: the world
       lacks what the task needs (no overdue Home task, say).
     - A `missing:` or `unexpected:` reason on the reference stops the gate and is shown to you: the verifier or
       the reference is wrong, and leaving those worlds out quietly would hide it.
  3. Wrong solutions only label which traps each world has. One that PASSes on every world is flagged for your
     review: either it isn't really wrong, or the verifier is too loose.
  4. A task needs at least 10 usable worlds out of 50.
- **D17:** a task's difficulty depends on the model: 5/5 for the teacher can be 0/3 for the student. Measured pass
  rates per task × model say it better than a level guessed in advance. What tasks and worlds do record are facts,
  such as which traps a world has.
- **D18:** the new tables must fit the verifier library, which compares every table with the world's start
  (`world.check()`). The constraints are in 3.4a's *Builds*.

---

## Why this order

- **3.0 first.** It is reading, not building, and its decision (D1) can take time: you can decide while 3.1–3.6
  are built. It must be settled before 3.7, the first run whose attempts may become training data.
- **The tools (3.1–3.3) before the tasks.** They are quick, and they make your reviews cheaper. Each new task gets a
  quick batch (8 teacher runs, a minute or two) before you see it, so you review a verifier together with real runs
  and their FAIL reasons, not only its gates. todo/001 is enough to build and test the tools.
- **Inside 3.4, the app before its worlds, the worlds before the gate, the gate before the tasks.**
  - The app grows first (3.4a), so its tools can be frozen and the generator is written once, for the final
    schema. The task list (D10) is drafted at its start, because it decides the tools and what the worlds must
    contain.
  - The world mechanics (3.4b) come before the generator (3.4c), so they are tested on w000 and one hand-written
    world first.
  - The gate (3.4d) needs the worlds, and every new task (3.4e) needs the gate.
- **To-do tasks (3.4) before the second app (3.5).** The to-do app exists, so the task-writing pattern, the
  worlds, the gate, the verifier helpers (D7) and the review rhythm get worked out on a known app first. The
  second app then gets them from the template, and building it overlaps with your sign-offs of the to-do tasks.
- **The big run (3.7) after all the building.** It needs every task signed off and the platform line decided. It
  starts with a short pilot that sets how many attempts run at once.
- **Hand review (3.8) last,** from a sample of that run.

Who waits on whom:

```
Claude builds:  3.0 → 3.1 → 3.2 → 3.3 → 3.4a → 3.4b → 3.4c → 3.4d → 3.4e → 3.5 → 3.6 → 3.7 → (3.8) → 3.9
You:            D1 any time before 3.7
                D2–D5 before 3.1 and 3.2
                D10 and D18 before 3.4a; look at the page
                3.4c: review the word lists and a few worlds
                D7 before 3.4e; then sign off the to-do verifiers in groups, while 3.5 is built
                D11 before 3.5; sign off the second app's verifiers during 3.6
                D12, D13 and the go-ahead for 3.7
                3.8: read 20 trajectories
```

---

## Where we end up

Commands:

```
uv run foundry stack up todo -n 4          # new: stacks todo-s1 … todo-s4
uv run foundry stack ls                    # new: each stack: env hash, state, busy or free, page and ports
uv run foundry stack down todo             # new: remove them

uv run foundry run todo/001 --stack todo-s2 --world w007   # on that stack and world
                                           # (defaults: the env's own stack, w000)

uv run python envs/todo/worlds/generate.py # new: writes the worlds w001…w049
uv run foundry reset todo --world w007     # new: load a world on a stack, to look at it
uv run foundry gate 'todo/*'               # new: hand gates on w000, then every world; writes worlds.json
uv run foundry gate --stale                # new: only the tasks whose worlds.json is out of date

uv run foundry batch run --tasks 'todo/*' 'calendar/*' --models glm-5.3,glm-5.3-flash -k 5   # new
uv run foundry batch resume <batch>        # new: run what an interrupted batch left
uv run foundry report <batch|latest>       # new: pass rates per task × model
uv run foundry sample <batch> -n 20        # new: attempts to read by hand, in batches/<batch>/review.md
uv run foundry show <attempt>              # as today
```

One batch:

```
foundry batch run   (one process on the Mac)
  │ plan: tasks × models × K, rep by rep              → batches/<batch>/batch.json
  │   each (task, rep) gets a world from the task's worlds.json; every model at that rep runs on it
  │ stacks: starts the ones it needs, restarts stale ones; builds the runner image once
  │
  │ loop: take the next attempt and a free stack of its env
  │   └─ child process: foundry run <task> --model M --stack todo-s2 --world w007 --batch <batch>:<n>
  │        the single-attempt path: lock the stack, health, reset to the world, spec, runner container
  │        (+ model proxy), remove them, health, verify, label
  │        files → runs/<attempt>/ (as today)        terminal output → batches/<batch>/console/<n>.log
  │   exit 0 or 2: a result · 3 (INFRA): retried once · 1 (could not start): start no more attempts
  │
  └ at the end: prints the report

Docker
 ┌ todo-s1 ───────────────────┐ ┌ todo-s2 ───────────────────┐   ┌ calendar-s1 ───────────────┐
 │ db backend mcp control     │ │ db backend mcp control     │   │ db backend mcp control     │
 │ frontend                   │ │ frontend                   │   │ frontend                   │
 │ agent network: mcp, runner │ │ agent network: mcp, runner │   │ agent network: mcp, runner │
 └────────────────────────────┘ └────────────────────────────┘   └────────────────────────────┘
   one attempt at a time on each; reset before every attempt
```

Why it is shaped like this:
- **A batch reuses the single attempt.** It runs `foundry run` as a child process for each attempt, so it gets the
  same labels, files and exit codes, and the Ctrl-C and timeout handling that are already tested. A crash or hang in
  one attempt cannot take the others down. The batch only plans, schedules and records.
- **Isolation by stack.** Verifiers compare the whole database with its start state, so an attempt must be the only writer
  of its stack. A lock per stack makes that a rule, for batches and for terminal runs alike.
- **The attempt record barely changes.** `runs/<attempt>/` keeps its files; the log's first line gains three fields
  (`stack`, `batch`, `world`). The batch record points at attempts, and the report is built from their
  `attempt.json`.
- **Worlds are files, checked ahead of time.** A batch never meets a world it hasn't been checked on: `foundry
  gate` has already run the task on every world and written the ones it fits into `worlds.json`.
- **The same layout works on a server.** Control runs where Docker is, and everything else is containers. Phase 3
  runs on the Mac, but nothing ties it there.

Code:

```
src/foundry/stacks.py      stack up, down and ls; ports; the stack lock; the env-hash stamp
src/foundry/batch.py       the plan, the scheduler, batch.json, resume
src/foundry/report.py      pass rates, the attempt list, the sample
src/foundry/gates.py       the hand gates and the world checks; worlds.json
src/foundry/toolbox.py     the solutions' MCP client, limited to the task's tools
src/sims/verify/dates.py   date slots in prompts, shared with verifiers
envs/todo/compose.yaml, envs/_template/compose.yaml     shared image names; "any free port"
envs/todo/worlds/          w000 (hand-written), generate.py, words/, w001…w049
envs/calendar/             the second app (D11), with its own worlds
tasks/todo/002…, tasks/calendar/001…     each with solution.py and worlds.json
batches/                   one folder per batch (git-ignored, like runs/)
.foundry/locks/            one lock file per stack (git-ignored)
notes/notes05.md           Phase 3's notes: the platform research, task design, results, the review
```

---

## 3.0 Platform line: research ✅

**Goal:** know everything the harness's `platform` setting changes, so you can decide (D1) what training runs
present before 3.7 collects attempts that count.

**Background:**
- The harness writes "You run on <OS>." into the system prompt. In the runner's container it says Linux; with
  `--host` on the Mac, macOS.
- You don't want trajectories tied to one machine.
- You don't want the harness changed (no opt-out, no empty value) before everything `platform` controls is known.

**Builds** (no code):
- Every use of `platform` in the harness at the pinned commit, and what each one does. Starting points from a
  first look:
  - the prompt line (`lib/prompt.ts`, `PLATFORM_LABELS`);
  - which skills are offered (`lib/tools/skills/catalog-loader.ts`, `skill-state.ts`: each skill declares its
    platforms);
  - how `exec` starts processes (`lib/tools/exec/runner.ts`);
  - hardware and model-fit reads (`lib/harness.ts`, `lib/residency/`);
  - where the SDK keeps its files (`lib/sdk-storage.ts`);
  - and how the runner sets or records it today (`foundry/runner/attempt.ts`).
- For each use: what it changes for today's MCP-only tasks, and what it will change for file, office and `exec`
  tasks later.
- Which platforms QVAC ships on, and what the student will see there.
- The options, and what each costs. For example: keep the container's line; give the harness the student's
  deployment platform through its existing `platform` option; vary it across attempts.
- Written up in `notes/notes05.md` §1.

**Decide first:** nothing.

**Check:** the write-up accounts for every use of `platform` that a grep finds in the harness at the pin. Then
**you** decide D1, any time before 3.7. Whatever is decided is built in 3.7, or earlier if it is small.

**Result:** closed 2026-12-10. Write-up in `notes/notes05.md` §1. The harness keeps two platforms apart: the
*declared* one (the `platform` option, default the real OS) sets only the prompt line, which skills are offered and
their readiness checks; the *real* one (`process.platform`) drives `exec`, the command environment, the sandboxes,
path case and hardware reads. So `exec` follows the real OS, not the option (the plan's starting list had it under
`platform`). Foundry passes no option and offers no skills, so today the setting changes only the prompt line.
D1: the line states the real host the attempt ran on (Linux in the container, macOS under `--host`). Nothing to
build: this is today's behaviour. Other OSes, if ever needed, come from running on them for real.

---

## 3.1 Stacks ✅

**Goal:** several copies of an env run side by side, and an attempt runs on one of them with it to itself.

**Builds:**
- **Commands:**
  - `uv run foundry stack up <env> -n N [--recreate]` starts stacks `<env>-s1` … `<env>-sN`, each its own Compose
    project (`docker compose -p`);
  - `foundry stack ls` lists them: env hash, running or not, busy or free, the page's URL, ports;
  - `foundry stack down <env>` removes them and their volumes.
- **The env's own stack stays as it is.** `todo`, from `envs/todo/.env`, is the one you watch, the gate tests use
  and a plain `foundry run` uses. Batches never use it.
- **Ports:** Docker picks free host ports, still on 127.0.0.1 (D3), and Foundry reads them back with `docker
  compose port`. The env compose files take an empty port setting to mean "any free port". The control token is
  the env's own, from `envs/<env>/.env`.
- **Images:** built once per env hash and shared by every stack of that env (named with `image:` in the env compose
  files), not built again for each stack.
- **Stale stacks:** a stack records the env hash it was started from, as a Docker label.
  - `foundry run` on a stack whose hash differs from the env code on disk is refused, with the command that
    restarts it.
  - On the env's own stack this is only a warning (it was never checked before).
- **`foundry run <task> --stack <name>`:** health, reset, verify, the runner's container and the model proxy all go
  to that stack's project and its agent network.
- **One attempt per stack** (carried from the removed bridge hardening sheet):
  - every `foundry run` holds a lock on its stack from the first health check to the label: a lock file in
    `.foundry/locks/`, which the system frees when the process ends, however it ends;
  - a second run on a busy stack is refused (exit 1);
  - this covers the env's own stack too: two terminals can no longer run on it at once.
- **Stop before verify** (also carried over): once the runner ends, however it ended, control removes the runner's
  container and the model proxy by name, before the after-run health check and verify. Today the runner's
  container is removed by name only after a timeout or Ctrl-C; any other end of the compose client (killed,
  crashed) would leave it running, free to write after verify or into the next attempt.
- **The log:** `attempt-start` gains `stack: {name, project, envHash}`. This is an added field, so the schema is
  updated and `v` stays 1. `foundry show` prints it in the header.
- **The template:** `envs/_template` gets the same compose changes and a line in its README.

**Decide first:** D2, D3.

**Check:**
- Tests:
  - stack names and projects;
  - reading ports;
  - the lock: a second run is refused, and the lock is freed after a crash;
  - the stale-stack refusal;
  - the runner and proxy removed on every exit path.
- By hand: `foundry stack up todo -n 4`, then four `foundry run todo/001 --stack todo-sN` started at the same time.
  Expected: four PASS, four different stacks in the logs, nothing left over in `docker ps`.
- Measured, and written in the Result: how long a stack takes to start, and how long a reset takes.

**Result:** closed 2026-12-10.
- **Built:**
  - `src/foundry/stacks.py`: `foundry stack up|ls|down`, the lock, the env-code check and the sweep of leftovers;
  - `foundry run --stack`;
  - `EnvDoors.for_stack`;
  - the runner and proxy removed by name on every exit path, before verify;
  - `stack` in the log header, the summary and `foundry show`;
  - the compose changes in `envs/todo` and `envs/_template`.
- **Changes from the plan:**
  - The images are tagged with the env hash (`sims-todo-<service>:<hash>`). The env's own stack, started by
    hand, uses the `dev` tag.
  - The env-hash label sits on the control container only.
  - A stack that runs old env code can't be detected on the env's own stack (started by hand, it carries no
    hash). So there it is warned about only when it carries a hash that differs, and the log records
    `envHash: null`.
  - `foundry run` turns SIGTERM into the Ctrl-C path, so a batch (3.2) can stop a run cleanly.
  - Before each attempt, under the lock, it removes any runner or proxy container that a killed run left on
    the stack. The lock alone could not cover that case: a SIGKILLed run frees the lock but leaves its
    containers running.
  - A container that can't be removed is an infra reason.
- **Check:**
  - 349 Python tests pass (the env's own included), and the runner's 74.
  - By hand: four `foundry run todo/001 --stack todo-sN` at once gave four PASS on four stacks. A fifth on
    the busy `todo-s1` was refused (exit 1), and `docker ps` was empty afterwards.
  - The env's own stack still PASSes.
  - SIGTERM in the middle of a run: INFRA, exit 3, nothing left over.
  - SIGKILL in the middle of a run: the lock was free, and the next run on that stack removed the two
    leftovers and PASSed.
  - An edit under `envs/todo/` made `todo-s1` "stale" and the run was refused, with the restart command.
- **Measured** on the Mac:
  - building the images: 29 s the first time, 2.5 s cached;
  - starting a stack: about 4.2 s each (four started one after another);
  - a reset: about 45 ms;
  - `stack down` of four: 6 s.

---

## 3.2 Batches ✅

**Goal:** one command runs tasks × models × K attempts over the stacks, in parallel, and keeps a record of the
batch.

**Builds:**
- **The command:** `uv run foundry batch run --tasks <ids or patterns> --models <names> -k K [--parallel N]
  [--timeout S] [--dry-run] [--yes]`.
  - **The plan:** every (task, model) pair K times, rep by rep (all pairs once, then all twice, ...), so a batch
    stopped early still covers every task.
  - It prints the plan (attempts per task and model, stacks needed) and asks before starting, unless `--yes`.
    `--dry-run` stops there.
  - `--parallel` is the number of attempts at once, counted over every env (D4). It starts the stacks it needs
    (per env, up to `--parallel`, never more than that env's share of the plan) and restarts stale ones.
  - It builds the runner image once, and every attempt uses that image, so a code change during the batch does not
    change what runs.
- **Each attempt is a child process:** `foundry run <task> --model M --stack S --batch <batch>:<n>`.
  - Its terminal output goes to `batches/<batch>/console/<n>.log`.
  - The batch prints one line per finished attempt:
    `[ 37/180] todo/004  glm-5.3  PASS  11.2 s  todo-s2  2026-12-11T10-02-11Z_todo-004_1a2b3c`
- **Local models** run on the host (`--host` for the child), one at a time, next to the container attempts. The
  batch checks `node` once before it starts.
- **Exit codes drive the batch:**
  - 0 (PASS) and 2 (FAIL) are results.
  - 3 (INFRA) is retried once as a new attempt (D5). Both are kept, and the first is marked as retried.
  - 1 (could not start) means the setup is broken (Docker, a stack, the image), so the batch starts no more
    attempts.
- **`batches/<batch>/batch.json`:**
  - what was asked: the command, the tasks with their hashes, the models, K, the SIMS and harness commits, the
    image;
  - each planned attempt: its state (pending, running, done), stack, attempt id and label;
  - rewritten whole after every change (written to a temporary file, then renamed), so it is never half-written;
  - `batches/` is git-ignored, like `runs/`.
- **Stopping:**
  - Ctrl-C once: no new attempts; the running ones finish.
  - Ctrl-C twice: the running ones are stopped. Each child stops its runner and labels the attempt INFRA, as
    `foundry run` does today.
  - `foundry batch resume <batch>` runs what is left.
- **The log:** `attempt-start` gains `batch: {id, n}`.

**Decide first:** D4, D5.

**Check:**
- Tests with a fake child process:
  - the plan's order;
  - the retry on exit 3 and the stop on exit 1;
  - Ctrl-C once and twice;
  - resume;
  - a `batch.json` that survives the batch process being killed.
- By hand: `foundry batch run --tasks todo/001 --models glm-5.3-flash -k 8 --parallel 4`. Expected: 8 attempts on 4
  stacks, never two on one stack at the same time (from the logs' times), and a complete `batch.json`.

**Result:** closed 2026-12-10.
- **Built:**
  - `src/foundry/batch.py`: the plan, `batches/<batch>/batch.json`, the scheduler, resume;
  - `foundry batch run` and `foundry batch resume <batch|latest>`;
  - for batches, `foundry run` gains `--batch <batch>:<n>`, `--attempt-id` and `--image`;
  - `batch: {id, n}` in the log header, the summary and `foundry show`.
- **Changes from the plan:**
  - `--parallel` counts attempts over every env together (D4). There is one K per batch (owner): a quick batch is
    two commands.
  - The batch names each attempt's id before it starts the child, so it always knows which `runs/` folder belongs
    to which entry, and resume can tell a finished attempt from a lost one.
  - The child gets the batch's runner image with `--image`. It never builds one, and refuses a missing one.
    Local-model attempts run on the host, on the code on disk, so the rule of no edits during a batch covers them.
  - A busy stack now makes `foundry run` exit 4, not 1, so a batch tells "another run took this stack" from "the
    setup is broken". The batch also skips a stack someone else holds before starting a child there, and an
    entry whose child found its stack busy waits for another.
  - Children run in their own sessions, so the terminal's Ctrl-C reaches only the batch. Ctrl-C a third time kills
    the children; a killed run's containers are removed by the next run on its stack (3.1).
  - Attempts stopped by Ctrl-C twice get a new pending entry that does not use up the D5 retry. A child still
    running 5 minutes past its own timeout is stopped, then killed; an attempt that leaves no `attempt.json` is
    "lost" and handled like INFRA.
  - `batch.lock` keeps two processes off one batch. A child that outlives a killed batch is watched by its pid on
    resume (after checking the pid is still that attempt's `foundry run`), not run again.
  - At the end the batch prints totals by label; the report is 3.3's.
- **Check:**
  - 381 Python tests pass (31 new in `tests/test_batch.py`, over a fake `foundry run` in `tests/fixtures/`), and
    the runner's 74.
  - By hand, the batch above: 8 PASS on `todo-s1`…`todo-s4`, two per stack and never overlapping (from
    `batch.json`'s times), every log with its batch, stack and the batch's image, and nothing left in `docker ps`.
  - SIGINT twice to a running batch: exit 130, the two running attempts INFRA ("runner stopped by Ctrl-C"), no
    runner left; `batch resume latest` then ran the 4 entries left: 4 PASS.
  - `kill -9` of a running batch: `batch.json` whole, its two children ran on; resume watched them to the end
    (2 PASS) and ran nothing twice.
- **Measured** on the Mac: setup before the first attempt took 21 s (runner image present, env images 4.2 s
  cached, four stacks started one after another at about 4 s each); the batch adds about 0.5 s per attempt
  (the child process and its checks). An attempt at todo/001 on flash took 8–10 s, so 8 at `--parallel 4` took
  20 s after setup.

---

## 3.3 Report and sample ✅

**Goal:** pass rates per task × model in the terminal, and a fair way to pick attempts to read by hand.

**Builds:**
- **`uv run foundry report <batch|latest> [--json]`**, built from `batch.json` and each attempt's `attempt.json`:

  ```
  task       model          PASS FAIL INFRA  rate  median s  median tokens  tool calls
  todo/001   glm-5.3           5    0     0   5/5     11.2         7.3K            4
  todo/001   local             1    2     0   1/3     18.7        12.0K            6
             FAIL reasons: unexpected: tasks 8 (×2)
  ```

  - **rate** is PASS out of PASS + FAIL, shown as a count. With 3–5 attempts a percentage claims more than it
    knows. INFRA is counted apart and never in the rate.
  - Under each task, the verifier's FAIL reasons with counts. This is the fastest way to tell whether a task, its
    prompt or its verifier is wrong.
  - Totals per model, and the batch's total tokens and time.
  - Warnings:
    - a task that ran under more than one task hash in the batch (its prompt or verifier changed mid-batch);
    - attempts from a dirty tree or off the harness pin.
- **`foundry report <batch> --list [--label L] [--task T] [--model M]`:** the attempts (id, task, model, label,
  time), to pick ones to open with `foundry show`.
- **`uv run foundry sample <batch> -n 20 [--seed N]`:** picks attempts for hand review (the mix of D14) and writes
  `batches/<batch>/review.md`. It holds a table with the attempt id, task, model and label, empty columns for your
  verdict (good, bad, unsure) and your note, and the review checklist from 3.8 at the top.
- **The end of a batch:** `foundry batch run` prints the report when it finishes.
- **The task check** (added in 3.3, from the owner): control reads `verifier.py` afresh at every verify, so a task
  edited while an attempt runs would judge it with code its record does not name. `foundry run` hashes the task
  again after verify; if the hash differs from the one taken at the start, the attempt is INFRA ("task changed
  during the attempt"), its verdict is not kept, and a batch retries it once on the new version.

**How to read a pass rate:**
- **The teacher at 0/5:** the task, its prompt or its verifier is probably wrong. Read the FAIL reasons first.
- **Every model passes, the student too:** the task teaches the student nothing.
- **The teacher high, the student low:** this is where training data should help most.
- **The teacher split (say 3/5):** often an ambiguous prompt. Read one PASS and one FAIL side by side.

**Decide first:** nothing.

**Check:**
- Tests over recorded attempts:
  - the counts and k/n;
  - INFRA kept apart;
  - mixed task hashes warned about;
  - the sample's mix, and the same sample for the same seed.
- The report of 3.2's batch agrees with its `attempt.json` files.

**Result:** closed 2026-12-10.
- **Built:**
  - `src/foundry/report.py`: the report (`foundry report`, `--json`, `--list` with `--label`, `--task`,
    `--model`) and the sample (`foundry sample`), read only from `batch.json` and the `attempt.json` of the
    attempts it names;
  - `foundry batch run` and `batch resume` end with the report (it replaces 3.2's totals line);
  - the task check in `foundry run` (`src/foundry/attempt.py`).
- **How attempts count** (settled while building):
  - the rate is PASS out of PASS + FAIL; INFRA never counts in it, and an entry that left no `attempt.json`
    ("lost") counts as INFRA, with its reason;
  - a retried attempt and its retry each count by their own label; the totals say how many were retried;
  - entries not done yet are in no row, and the report says how many are left, with the resume command;
  - medians (time, tokens, tool calls) are over PASS and FAIL only: an INFRA attempt was cut short. The batch's
    total tokens count every attempt, INFRA included;
  - the model is the entry's name (glm-5.3-flash), not `attempt.json`'s `model` (the harness's catalogue name).
- **Changes from the plan:**
  - A task that ran under more than one version in a batch gets one row per version (its 12-hex hash), never
    added together, plus the warning. A single version other than the one the batch started with is warned
    about too.
  - INFRA reasons are listed under each row, like the FAIL reasons, with counts.
  - Attempts that ran on other code than the batch recorded (local models use the code on disk) are warned about.
  - `sample` takes `--fail N` (default 30 % of n, D14's 6 in 20), picks FAILs first, then one attempt for every
    task not yet picked, then PASSes, each step spread over tasks and models, and says what it could not pick.
    Without `--seed` it chooses one and writes it into `review.md`, with the command that repeats the pick.
  - `review.md` gains a *Claude's note* column (for 3.8), and is never written over: it may hold your
    verdicts. `--force` writes it anew.
- **Check:**
  - 402 Python tests pass (19 new in `tests/test_report.py`, 2 new for the task check), and the runner's 74.
  - The reports of 3.2's three batches agree with their `attempt.json` files: counts per task × model and total
    tokens, checked by a separate count.
  - `foundry sample` with the same seed wrote the same `review.md`; a second run without `--force` was refused.
  - By hand: `verifier.py` of todo/001 edited 3 s into a real attempt on glm-5.3-flash. The verifier said PASS,
    the attempt was INFRA, exit 3, "task changed during the attempt: 69b76890e365 at start, 5e2063dff94f after
    verify". The file was restored, and the next attempt PASSed.

---

## 3.4 To-do tasks, on worlds

3.4 was rebuilt on 2026-12-10, after research and a discussion with the owner (`notes/notes05.md` §2):
- tasks start from many generated worlds, not one seed (D6);
- each task is checked on every world before use, by a reference solution and a few wrong ones (D16);
- the app is made complete first and its tools frozen (D9).

It is built in five parts, closed one after another.

## 3.4a The to-do app grows ✅

**Goal:** the to-do app gains what more varied tasks need (reopen, tags, subtasks, reminders with a time) and its
own clock. Then its tool list is frozen: tasks choose from these tools and never add their own (D9).

**Decide first:**
- **D10:** the task list, about 9 tasks, redrafted from Appendix A for the grown app and the worlds. For each task:
  the tools it needs, the items its prompt names, and the situations it needs in a world.
- **D18:** the data model and the tools that list needs. Claude proposes them, within the constraints below; you
  agree.

**Decided (D18, 2026-12-10):**
- **Schema:**
  - `sims_world (name text PRIMARY KEY, now timestamp(0))`: the world's name (`wNNN`) and its local date and time,
    fixed for the attempt; one row only (a unique index on `((true))`).
  - `tasks.tags text[]`: lowercase, unique and sorted, enforced by a CHECK. Each tag is 1–30 characters of
    `a-z 0-9 -`, at most 10 per task.
  - `tasks.remind_at timestamp(0)`: world-local, whole minutes, null when there is none.
  - `subtasks (id, task_id → tasks ON DELETE CASCADE, title, done)`, ordered by id.
  - `activity` gains `row_table` (`tasks` or `subtasks`) and `row_id`; it keeps `task_id` for the page. Tag
    changes are `update`s of the task.
- **Timestamps:** `created_at`, `updated_at` and `completed_at` stay real-time bookkeeping and out of every tool's
  output (a test pins it). The world's clock is frozen during an attempt, so `updated_at` would stop moving, and the
  page's change highlighting relies on it.
- **The library:** `Deleted(task)` covers the subtask rows its cascade removes; a cascade under an unexpected
  deletion is folded into the parent's reason. `World` reads cascades from Postgres's foreign keys. `verify.toml`'s
  `[activity]` names a `table_column`; the template's fixed `row_table` form keeps working.
- **The 14 tools:**
  - `list_tasks` gains a tag filter, and shows tags, the reminder and a subtask count; the top level gains `now`;
  - `create_task` gains tags and a reminder; `update_task` gains a reminder (an empty string clears it);
  - `get_task`, `reopen_task`, `add_tags`, `remove_tags`;
  - `add_subtask`, `complete_subtask`, `reopen_subtask`, `rename_subtask`, `delete_subtask`;
  - `complete_task` leaves subtasks alone; `delete_task` deletes them.
- **No people directory.** 3.5's calendar starts its own.
- **The page** shows the world's date and time, and does everything the tools can (owner, 2026-12-10, replacing
  "show only"):
  - it creates a task with every field: notes, tags and a reminder included;
  - it adds and removes tags, and sets, changes and clears reminders;
  - it adds, ticks, unticks, renames and deletes subtasks;
  - it filters by status, priority and tag, besides the list.

**Builds:**
- **The data model** (D18). The constraints that make it fit the verifier library:
  - tags: a sorted `text[]` column on `tasks`, so a tag change is a change to the task, which `world.check()`
    already compares;
  - subtasks: their own table, deleted with their task (`ON DELETE CASCADE`). `sims.verify` counts the rows a
    cascade removes as part of an expected `Deleted(task)`, so a verifier doesn't list them;
  - activity rows record the table and the row they wrote, and `World.touched()` reads both (the activity
    settings in `verify.toml`). Today it maps every activity row to a task, so a subtask edit would be reported as
    a change to its task;
  - `complete_task` leaves subtasks alone;
  - reminders: `tasks.remind_at`, a date and time in the world's local time;
  - the world's clock: a `sims_world` table holding the world's name and its "now", with a single-column primary
    key (`take_snapshot` refuses tables without one).
- **The backend:**
  - routes for all of it, each writing the activity log;
  - `/meta/today` returns the date and the time, from `sims_world`;
  - the timestamps it writes use the world's clock, or stay out of every tool's output (settled in D18).
- **The MCP tools:**
  - `reopen_task`;
  - `get_task`: everything about one task, its subtasks included;
  - adding and removing tags; adding, completing, reopening and deleting subtasks;
  - reminders on create and update;
  - `list_tasks` shows tags, a subtask count and the reminder, and filters by tag.

  Descriptions written for the model, and reviewed with D18.
- **The runner offers each task only its allowed tools.** Until now the bridge required the env's tool list to
  equal the task's (`foundry/runner/bridge.ts`), so any new tool would make every todo/001 attempt INFRA. Now the
  bridge drops the tools a task doesn't allow. A tool the task allows but the env lacks is still INFRA. Runner
  tests cover both.
- **w000** (today's seed) gains tags, subtasks and reminders on its 15 tasks, and whatever else D10's tasks need
  for their hand gates, without changing todo/001's answer. todo/001's gates are rerun.
- **The page** shows tags, subtasks, reminders and the world's date and time, and keeps them fresh (it caches
  today and the lists forever now). `gen:api` regenerates its types.
- **The freeze:** `tools_list.snapshot.json` regenerated; `envs/todo/README.md` says that changing the tools is an
  env change, made only with your OK.
- **The library in a stack's stamp** (moved here from `docs/deferred.md`): each control container imports
  `src/sims/verify` once at start, and the env hash a stack is stamped with covers only `envs/<env>/`. So after a
  library edit, a running stack keeps the old code and is not flagged stale. 3.4a changes the library, and the gate
  (3.4d) depends on it, so the stamp now covers `src/sims/verify` too.
- **Stale advice fixed:** `src/foundry/stacks.py` and `envs/todo/tests/conftest.py` say `docker compose up -d
  --build`. A schema change needs `docker compose down -v` first, because Postgres loads the schema only into an
  empty volume.

**Check:**
- Every test passes: Python, the runner's, the env's (new ones for each route and tool).
- todo/001's gates pass unchanged, and `foundry run todo/001` PASSes. Its tool listing may change (`toolsHash`) if
  `list_tasks` changed; its verifier doesn't, so it needs no new sign-off.
- **You** look at the page.

**Result:** closed 2026-12-10.
- Built as D18 decided:
  - the schema: `sims_world` (the world's name and clock), tags, reminders, subtasks, and activity rows that name
    their table;
  - the backend's routes and the 14 MCP tools, frozen in `tools_list.snapshot.json`;
  - the bridge offers each task only its allowed tools;
  - w000 grown (18 tasks, 10 subtasks, tags, reminders) without changing todo/001's answer;
  - `src/sims/verify` in a stack's stamp;
  - the stale `docker compose` advice fixed.
- Changed from the plan, at the owner's request: the page edits everything the tools can, and was redesigned (top
  bar with the clock, filter bar, task details panel).
- Checks:
  - 430 Python, 49 env and 75 runner tests pass;
  - todo/001's gates pass unchanged;
  - `foundry run todo/001` PASSes on the committed tree (glm-5.3);
  - the owner looked at the page.
- Control still reads "today" from `SIMS_TODAY`; 3.4b removes it, as planned.

---

## 3.4b Worlds: the mechanics ✅

**Goal:** reset can load any of several worlds, each with its own date and time, and every attempt records the
world it ran on.

**Builds:**
- **Worlds are files.** `envs/todo/db/seed.sql` becomes `envs/todo/worlds/w000.sql`, its clock at Thursday
  2026-12-03 10:00. A new database loads w000.
- **One clock.** `SIMS_TODAY` goes (compose, control, `.env.example`). Control reads the world's clock from
  `sims_world`, as the backend has done since 3.4a (`/meta/today` returns `{today, now, world}`).
- **Control:**
  - `/reset` takes `{"world": "w007"}`, and loads w000 when there is no body, so the gate tests and plain terminal
    runs work as before;
  - the name must be `w` and three digits (422 if not), and the file must exist (404 if not). Worlds are loaded
    from `envs/todo/worlds/`, mounted read-only;
  - the reply names the world and its now;
  - `World` gains `world.clock` (the world's date and time) beside `world.today`. (`world.now(table)` is already
    the table as it is now, so the plan's `world.now` was renamed: owner, 2026-12-10.)
- **Foundry:**
  - `EnvDoors.reset(world)`;
  - `foundry run --world`, default w000;
  - `world` in the log's first line (an added field: the schema gains it, and `v` stays 1), in `attempt.json` and
    in `foundry show`.
- **The stamp's time.** The runner's spec carries the world's time as well as its date (spec version 4, on both
  sides: a `time` field beside `today`), and the runner stamps it (`foundry/runner/clock.ts`). So the model sees the world's day and time, not
  always 10:00. `label.py` already makes an attempt INFRA when the stamp's date and the verifier's differ; the time
  is checked the same way.

**Check:**
- Every test passes, including new ones:
  - each world loads, and a new row can be created in it (this catches a world that forgets to reset its id
    sequence);
  - a bad or unknown world name is refused.
- A hand-written `w001` with another date and time: `foundry run todo/001 --world w001` gives the right verdict,
  and its stamp shows w001's day and time. w000 as before.
- The time a reset takes, measured again.

**Result:** closed 2026-12-10.
- **Built as planned:**
  - `envs/todo/worlds/w000.sql`, which was `db/seed.sql`;
  - control's `/reset {"world"}`: 422 for a bad name, 404 for a missing file, 500 when a world file names
    another world in `sims_world`; the reply is `{status, world, now}`;
  - `/verify` hands the verifier the clock of the world as loaded (`sims_seed.sims_world`);
  - `SIMS_TODAY` is gone;
  - `World(conn, clock, config)`, with `world.clock` and `world.today`, and the verdict's details carry `clock`;
  - `EnvDoors.reset(world)` and `world_clock()`: the latter replaces `world_today()` and reads
    `{today, now, world}`;
  - `foundry run --world`, checked before the lock;
  - `world` in the log's first line, in `attempt.json` and in `foundry show`; the reset and `today` lines carry
    the world and its `now`;
  - spec v4, with `time`; the runner's unused `worldToday()` and its fixed `STAMP_TIME` removed;
  - `label.py` compares the verifier's `clock` with the stamped time.
- **Added beyond the plan:**
  - the app reporting another world than the one reset to is INFRA, and no runner starts;
  - the template comes along (owner, 2026-12-10), so its control stays identical to todo's: `sims_world` in its
    schema, `worlds/w000.sql`, `/meta/today` from `sims_world`, the same compose mounts. 3.5's *The template
    first* keeps the rest.
- **w001** is hand-written from w000 (its header says how): ids +100, dates +101 days, clock Monday 2027-03-15
  18:30. So todo/001's answer there is 105, 106 and 108. 3.4c's generator replaces it.
- **Checks:**
  - 317 Python, 61 env (12 new) and 75 runner tests pass; todo/001's gates pass unchanged on w000;
  - `foundry run todo/001 --world w001` (glm-5.3) PASSes, completing 105, 106 and 108; the stamp is `Monday
    2027-03-15 18:30:00`;
  - the same on w000 PASSes as before (5 and 6, `Thursday 2026-12-03 10:00:00`);
  - a reset takes about 30 ms (median of 20, both worlds).
- **Not done here:** the pool stacks (`todo-s1`…`s4`) are stale until a batch or `stack up --recreate` restarts
  them. Batches still run on w000 until 3.4d assigns worlds.

---

## 3.4c Worlds: the generator ✅

**Goal:** 50 to-do worlds, made by code that belongs to the env, so attempts start from varied data and dates.

**Builds:**
- **`envs/todo/worlds/generate.py`.** From a world number it always makes the same world. It writes `w001`–`w049`;
  w000 stays hand-written. Per world it varies:
  - the date (2026–2027) and the time (07:00–21:00);
  - ids;
  - how many tasks each list has (the lists stay Work, Home and Errands, which the tools name);
  - titles and notes, from word lists in `envs/todo/worlds/words/`;
  - due dates, relative to the world's today, and some tasks with none;
  - which tasks are done, their priority, tags, subtasks and reminders.
- **What it guarantees:** the items D10's prompts name appear in most worlds, with their own ids, lists and dates
  (Appendix A):
  - the birthday gift task, outside Home;
  - the dry-cleaning task, with a note `Ticket NNNN.` and more text after it;
  - the library-books task, done, usually with done subtasks;
  - urgent tags on done tasks and on open ones;
  - tasks in all three subtask states: all done, some done, none;
  - tasks due tomorrow, with and without reminders;
  - overdue tasks in several lists.

  Situations such as "due today" or "overdue but done" come by chance, so some worlds have no trap for a given
  task, as in real use (D6).
- **World sizes** (owner, 2026-12-10): every third world (w003, w006 … w048, 16 worlds) has 30–40 tasks, for
  todo/011; the others 12–24. Decided now because changing the generator later rewrites the worlds and makes every
  `worlds.json` stale.
- **`uv run foundry reset <env> --world wNNN [--stack S]`** (owner, 2026-12-10): loads a world on a stack without
  running a model, to look at it on the page (and later to check a gate by hand). Until now that took a curl with
  the control token.
- **The word lists:** written by Claude, reviewed by you. They are what the model reads in every trajectory.
- **The worlds are committed**, not only the generator. A world changes only through a visible diff, and the env
  hash covers the files, so stacks restart when they change.

**Check:**
- Running the generator again gives the committed files byte for byte.
- Every world loads (3.4b's test, now over all 50).
- **You** review the word lists and three worlds, on the page.

**Result:** closed 2026-12-11, after the owner reviewed the word lists and three worlds (built 2026-12-10).
- **Built:**
  - `envs/todo/worlds/generate.py`, which writes w001–w049 (the hand-written w001 is replaced);
  - the word lists in `envs/todo/worlds/words/`: 38 entries per list, the named items, 30 first names;
  - `envs/todo/tests/test_worlds.py` (no stack needed);
  - `uv run foundry reset` (owner);
  - each world file's header summarises it (what is overdue, due today and tomorrow, where the named items are),
    for review and readable diffs.
- **How it works,** decided in building (details in the generator's docstring):
  - **Choices come from sha256,** not Python's `random`: a choice is a hash of the world's number, the part of
    the world and a counter. So no Python version or machine changes a world. Each part (the clock, the size,
    each list's titles, each task, each situation) has its own draws, so a rule change moves only what it
    decides.
  - **Word-list entries are whole tasks:** a title with the notes, tags and checklist written for it. A
    prototype that drew tags and subtasks from separate pools gave "Fix the leaking kitchen tap" the tag
    `meeting`.
  - **Situations are placed where chance missed them** (`NEEDS`). If no task shows a situation a to-do task
    needs, one task not yet claimed by an earlier situation is changed to show it, in most worlds. Chance alone
    left 14 of 49 worlds without an open overdue Home task.
  - **Reserved words:** birthday, gift, present, dry clean, library, ticket and plumber appear only in the named
    items (or todo/002's new task), so a prompt naming one means one task.
- **Changed from the plan:**
  - **Beyond the plan:**
    - every weekday has exactly 7 worlds (chance gave Tuesday 2);
    - the page shows a reminder's year when it isn't the world's (worlds near New Year);
    - `check_world` takes the env, not the task, so `foundry reset` can use it.
  - **3.4b's test pinned to the hand-written w001** (`[105, 106, 108]`) now takes its expectation from the
    world's rows.
- **Coverage over the 49 worlds:** every minimum in `COVERAGE` is met.
  - Needs: 41–48 worlds each.
  - Traps: 21–49 worlds each.
  - Worlds with 30+ tasks: 16.
  - Tasks per world: 12–40, median 21.
- **Checks:**
  - `generate.py --check` matches all 49 files;
  - 291 env tests (all 50 worlds load and take new rows; 182 generator tests), 695 Python and 75 runner tests
    pass; ruff is clean outside the vendored harness;
  - `foundry run todo/001` (glm-5.3) PASSes on w001 (16 tasks; completes 386 and 391, leaves the overdue but
    done 389 and 393) and on w003 (31 tasks; completes 73, 74 and 81, leaves 76 and the task due today, 91).
    The stamp shows each world's day and time.
- **Reviewed by the owner (2026-12-11):**
  - the word lists: `envs/todo/worlds/words/` (named, work, home, errands, people);
  - three worlds, on the page with `uv run foundry reset todo --world <w>`:
    - w001: small, Monday 14:02;
    - w024: 38 tasks, Wednesday 08:01;
    - w025: New Year's Eve, 18:16. Its tomorrow is 2027, which shows the year on reminders.
- **Not done here:** the pool stack `todo-s1` is stale (the env changed) until a batch or `stack up --recreate`
  restarts it.

---

## 3.4d The gate ✅

**Goal:** a task is checked on every world, mechanically, before it is used, and batches run each task on the
worlds it fits.

**Builds:**
- **Two new files per task:**
  - `solution.py`: `solve(tools)`, the reference solution, and optional `wrong_<trap>(tools)` functions, each a
    plausible misreading of the prompt (for todo/001: "due today counts as overdue", "any list, not only Home").
    They act only through the task's allowed MCP tools, as the model does, and work out what to do from what the
    tools return, so they run on any world.
  - `worlds.json`, written by `foundry gate`: for every world, used or not (with the reason) and which traps it
    has; the flags for you; and what it was computed from:
    - the task's hash;
    - `solution.py`'s hash;
    - a hash of `src/sims/verify`;
    - a hash of the env's parts that change verdicts: db, worlds, backend, MCP, control, `verify.toml` (not the
      page, the README or the tests). For worlds, only the `wNNN.sql` files: not `generate.py` or `words/`,
      or a comment edited in the generator would make every `worlds.json` stale without changing a world
      (found in 3.4c).
- **`src/foundry/toolbox.py`:** the solutions' MCP client, from the host through the stack's published MCP port.
  - It refuses tools outside the task's list, and takes the `todo__` prefix off as the runner's bridge does.
  - One session per solution run.
  - A `sims/infra` result is a gate INFRA (retried once). An exception in a solution is a gate error, never "trap
    present".
  - `mcp` becomes a main dependency (it is a dev one today).
- **`src/foundry/gates.py`:**
  - the hand-gate runner, moved out of `tests/test_task_gates.py`, which now calls it. It now takes the stack's
    lock, skips a busy stack and checks the env code;
  - the world checks, on each world: reset, verify the untouched world, run `solve`, verify; then each wrong
    solution the same way. Verify only reads, so it is one reset per solution run;
  - D16's rules and flags.
- **`uv run foundry gate <tasks…> [--stale] [--stack S]`:**
  - runs on a free pool stack whose code is current, and starts one if there is none;
  - prints a table: worlds used, worlds left out and why, traps found, flags;
  - writes `worlds.json`. `--stale` picks the tasks whose `worlds.json` is out of date.
- **Batches spread over worlds:**
  - the plan refuses a task with no `worlds.json`, or a stale one, and prints the `foundry gate` command;
  - each (task, rep) gets a world, picked from the task's usable worlds with a seed recorded in `batch.json` (a
    fixed default). So every model at one rep runs on the same world, and the two commands of a quick batch line
    up;
  - each entry records its `world` and `traps`; the child gets `--world`; a retry keeps its world; resume checks
    the `worlds.json` hashes.
- **The report:** a world column in `--list` and in `review.md`. Splitting pass rates by traps waits for 3.7, when
  there are enough attempts per row.
- **todo/001:** its `solution.py` (`solve`, `wrong_due_today_counts`, `wrong_any_list`) and its `worlds.json`.

**Decide first:** D16 (decided).

**Check:**
- Unit tests:
  - the gate's rules, over fake doors and a fake toolbox;
  - world assignment in batches, over the fake child;
  - a static test that every task's `worlds.json` is fresh and meets D16 (no stack needed).
- `foundry gate todo/001` finds at least 10 usable worlds, and w000 has both traps.
- A deliberately wrong copy of todo/001's verifier (due today counted as overdue) is stopped by rule 2, with the
  hand gates off: the reference FAILs with `missing:` on worlds that have a Home task due today.
- A quick batch, todo/001 × glm-5.3-flash × 8: eight attempts on eight worlds, shown by the report's `--list`.
- How long `foundry gate` takes for one task, measured.

**Result:** closed 2026-12-11.
- **Built as planned,** with these changes (also in the change log):
  - **No "hand gates off" switch.** The gate always runs both rules and reports rule 1 (hand gates on w000) and
    rule 2 (worlds) apart, so a broken verifier shows its rule 2 stops even when the hand gates catch it too.
  - **`gates.json` is in `worlds.json`'s inputs** (rule 1 runs it), and `GATE_VERSION` marks every `worlds.json`
    stale when the gate's own rules change.
  - **Rule 2 stops on two more inconsistent-verifier cases:** the untouched world FAILs with a setup error but the
    reference PASSes; a wrong solution FAILs with a setup error.
  - **The gate waits for the stack's health door** (up to 30 s) after claiming it: the MCP service has no compose
    healthcheck, and the first run right after a restart failed with `mcp down` (`docs/deferred.md`).
  - Smaller: `stacks.up()` split into `build_images()` and `start()`, and a new `claim()` (a free current stack,
    else restart a free stale one, else start the next); `match_tasks` moved to `task.py`; `mcp` and `anyio` are
    main dependencies; `label.clock_mismatch()` shared by attempts and the gate; `EnvDoors.backend()` for the
    hand gates.
- **todo/001:** `uv run foundry gate todo/001` uses 48 worlds; w007 and w018 are left out ("setup error: the seed
  has no overdue open Home task"). Traps: `any_list` on all 48, `due_today_counts` on 33; w000 has both. No flags.
  Rule 1: all 11 hand cases as expected. Checked against the world files' headers.
- **The broken-verifier check:** a copy of todo/001 whose verifier counts due today as overdue (`todo/901`, deleted
  afterwards) stopped under rule 2 with `missing:` on 35 worlds: the 33 that have the due-today trap, and w007 and
  w018, which have an open Home task due today but none overdue. Rule 1 reported its 4 failing cases apart; rule 3 flagged
  too. Exit 2 in 9 s.
- **Timing:** 15 s for todo/001 on a current stack (50 worlds, 3 solutions each); 16 s with a stale stack
  restarted. A second run writes a byte-identical `worlds.json`.
- **The quick batch** (todo/001 × glm-5.3-flash × 8, seed 0): 8/8 PASS on 8 different worlds (w001, w004, w008,
  w015, w033, w034, w039, w049), each attempt stamped with its world's date; `--list` shows the world column.
- **Checks:** 769 Python tests (20 skipped, all in the vendored harness), 291 env tests and 75 runner tests pass;
  ruff is clean on `src/` and `tests/`.
- **Found on the way:** the killed-batch test raced. It killed the batch as soon as the record said "running",
  before the fake children had read their script, which the resume step then emptied. It now waits for the
  children's start markers.
- **Changed after closing (2026-12-11, owner; D8):** an untouched world that PASSes is no longer a stop.
  - In rule 2 the world is used, marked `alreadyDone` in `worlds.json` and on batch entries, and the gate warns. It
    warns louder when every usable world is already done.
  - In rule 1, the start case on w000 gives a warning, not a problem.
  - `GATE_VERSION` is 2, and todo/001 was gated again. Its file changed only in `v` and `"alreadyDone": 0`.
  - Checked with a temporary copy, `todo/902`, whose verifier had no setup error (deleted afterwards):
    - w007 and w018 were used and marked already done, with the warning;
    - exit 0, in 16 s.

---

## 3.4e To-do tasks 🔄

**Goal:** about 9 new to-do tasks (todo/002 onwards), each passing D16 over the worlds, with a quick batch and your
sign-off.

**Builds:**
- **Dates in prompts**, with the first group of tasks:
  - a prompt may hold date slots such as `{+8d}` or `{next saturday}`, filled from the world's today as "Friday
    11 December";
  - `src/sims/verify/dates.py` (standard library only) resolves them, and verifiers use the same code;
  - the log's first line keeps the prompt as written, and the world. After reset, Foundry fills the slots from
    `/meta/today` and gives the filled prompt to the runner (spec.json). The terminal's `user:` line moves to
    after the reset.
- **A task design table** in `notes/notes05.md`: each task's skill, steps, wrong solutions (its traps) and the
  items its prompt names. No difficulty column (D17). It keeps the set varied, not ten versions of todo/001.
- **Verifier helpers** the tasks need, in `src/sims/verify` with tests. At least the text matcher (D7).
- **Per task:** `task.yaml`; `task.md` (intent, traps, answer key); `verifier.py`; `solution.py`; `gates.json` (the
  correct cases and near misses, on w000); `worlds.json` from `foundry gate`.
- **A quick batch per task** once it passes the gate: glm-5.3 × 5 and glm-5.3-flash × 3, now over several worlds.
  - Claude reads every FAIL and at least one PASS, and writes what they show in the task's `task.md` (a *Teacher
    runs* section).
  - A task the teacher fails because of the task itself (an unclear prompt, a world it should not use) is fixed
    before it reaches you.
- **Delivered in groups** of 3–4 tasks, so your sign-offs can start before all tasks are written.

**Decide first:** D7 and D8 (both decided 2026-12-11).

**Decided (owner, 2026-12-11):**
- **D7:** text the model writes is compared exactly after normalising case, runs of spaces, surrounding spaces and
  one trailing full stop. A verifier opts in field by field with `Text(...)`; unmarked fields stay exact.
- **Reminders when a due date moves** (todo/003, todo/008): either is right. The reminder may stay as it was, or
  move by the same amount as the due date (`AnyOf(...)` in `sims.verify`). Cleared or moved anywhere else FAILs.
- **Tools:** every new to-do task offers all 14 tools, as a deployment would. todo/001 keeps its 5, unchanged.
- **Slots:** `{+Nd}`, `{tomorrow}` and `{next <weekday>}` (the first such weekday strictly after today). A filled
  date reads "Friday 11 December", with the year when it isn't the world's year.
- **Delivery groups:** 002, 005, 008 (slots, text, items found by name); 003, 004, 006 (rules over many tasks);
  007, 009, 010 (notes, subtasks, reminders); 011 last.

**Check:**
- `foundry gate --stale` finds nothing to do, and `uv run pytest tests/test_task_gates.py` passes for every task,
  with todo/001 unchanged.
- Every task has had its quick batch.
- **You** sign off each verifier: the line "Signed off by the owner on <date>" in its docstring, as in todo/001.

**Result:**

---

## 3.5 Second app ⬜

**Goal:** a second env, built from `envs/_template`, so the task set spans two apps. It also tests the template
that Phases 5 and 6 build on.

**Builds** (for a calendar, D11). Claude proposes the data model and tools at the start, for you to agree:
- **`envs/calendar/`:**
  - Postgres: calendars, events with start and end times, attendees, location, and the activity table;
  - the FastAPI backend;
  - 4–6 MCP tools, for example `list_events`, `create_event`, `update_event`, `delete_event`, `find_free_time`;
  - a page that refreshes live;
  - the template's control door, and `verify.toml`.
- **The template first:** `envs/_template` gets 3.4's remaining changes before the calendar is copied from it: a
  place for the generator, the activity rows that name their table, and the tools freeze rule. (The world's clock
  (`sims_world`), worlds and reset by world came in 3.4b.) Then, as before, whatever building this app shows is missing.
- **The world's clock with a time of day** comes from the template. A calendar task such as "my next meeting"
  depends on the time: `/meta/today` returns the world's date and time, and the stamp, the tools and the verifier
  agree on it. One time zone for the whole world.
- **Its worlds:** w000 hand-written, and a generator with its own word lists (people, places, event titles), as in
  3.4c. You review the word lists and a few worlds.
- **`tests/`**, following the template's checklist: backend, MCP, the infra marking, the `tools/list` snapshot,
  control, every world loading.

**Decide first:** D11; the calendar's task list (drafted like D10: each task's tools, the items it names, the
situations it needs); the data model and the tools that list needs.
- Leaning from the 2026-12-10 discussion (not decided): one time zone; no users, so no invitations or reminders;
  all-day events; a `get_event` tool beside `list_events`; `find_free_time` built, and offered or not per task;
  attendees chosen from a fixed people directory (by email, with a `find_people` tool), so names can't be
  misspelt. Recurrence is still open.
- People: 3.4a added no people directory to the to-do world (D18), so the calendar designs its own.

**Check:**
- Its tests pass.
- `foundry stack up calendar -n 2` works.
- A throwaway task passes `foundry gate` over the calendar's worlds, and runs end to end on glm-5.3-flash with the
  right verdict.
- **You** look at the app's page during a run, and review its word lists and a few worlds.

**Result:**

---

## 3.6 Second-app tasks ⬜

**Goal:** about 8 tasks on the second app, so Phase 3 has 15–20 tasks.

**Builds:** the same as 3.4e: the design table, then per task `task.yaml`, `task.md`, `verifier.py`,
`solution.py`, `gates.json`, `worlds.json` and a quick batch, delivered in groups. Calendar skills to cover, as a
starting point:
- move an event;
- cancel events by a rule;
- schedule into the first free slot;
- add someone to every event that matches a rule;
- find and fix a double booking;
- a long task over a busy week, sized so a run must summarise at the student's window.

**Decide first:** nothing new. The task list is agreed at the start of 3.5, because it decides the calendar's
tools and what its worlds must contain (as D10 does for the to-do app).

**Check:** as 3.4e: every task passes D16 over the calendar's worlds. **You** sign off each verifier.

**Result:**

---

## 3.7 The 200-attempt batch ⬜

**Goal:** 200 finished attempts, and pass rates per task × model.

**Builds:**
- **The platform line**, as decided (D1): the real host, which is the harness's default, so nothing to build.
- **A pilot:** every task × glm-5.3-flash × 1, at `--parallel` 2, then 4, then 8 if the Mac keeps up.
  - Measured: time per attempt, memory, Bitdeer's 429s, reset and stack start times.
  - It sets the parallel setting for the batch, and settles D15's template database.
- **The batch** (D12), from a committed tree (D13) with every `worlds.json` fresh, after your go-ahead.
- **The report's split over worlds:** each pass rate also shown on the worlds with the task's traps and on those
  without, from the `traps` the batch entries record (since 3.4d). A model that passes only trap-free worlds has
  learned the wrong rule. With 3–5 attempts per row earlier, the split would be noise; 3.7 is the first batch big
  enough.
- **Fixes the batch calls for:** a task found broken is either fixed and only its attempts run again, or dropped.
  A verifier change goes back to you for sign-off.
- **`notes/notes05.md`:** the pass-rate table; the run's numbers (time, tokens, INFRA count and causes); what the
  rates say about each task.

**Decide first:** D12, D13. D1 must be made.

**Check:**
- 200 attempts labelled PASS or FAIL.
- `foundry report` gives pass rates per task × model.
- Every INFRA attempt has a known cause.

**Result:**

---

## 3.8 Hand review ⬜

**Goal:** 20 trajectories from the batch read by you. This catches what pass rates can't: a PASS for the wrong
reason, a FAIL that was actually right, and behaviour we don't want the student to learn.

**Builds:**
- `foundry sample <batch> -n 20` writes `batches/<batch>/review.md` (D14).
- **You** read each one with `foundry show <attempt> --thinking`, and fill in a verdict and a note. The checklist:
  - **PASS:** was it right for the right reasons? Not by luck, and not by a guess that the verifier cannot tell
    apart from a right answer.
  - **FAIL:** was it really wrong? Or is the verifier too strict, or the prompt ambiguous?
  - **As training data:** would you want the student to copy this trajectory as it is? Look for needless calls,
    odd retries, thinking that wanders, and claims the student could not make.
  - **The harness:** anything off in `tool_search`, summaries, nudges, the date stamp or the platform line.
- Claude reads the same 20 **after you**, and adds its notes next to yours, marked as Claude's. So you form your
  view before you read Claude's.
- **The findings** go in `notes/notes05.md`:
  - verifier fixes (yours to approve);
  - prompt fixes;
  - rules for which trajectories Phase 7 should keep.

**Decide first:** D14.

**Check:** 20 rows in `review.md` with your verdict. Every "bad" has a follow-up: fixed, or noted for Phase 4
or 7.

**Result:**

---

## 3.9 Close Phase 3 ⬜

**Builds:**
- `docs/00-project-overview.md`:
  - the words (stack, batch, world, gate, reference and wrong solutions);
  - the picture and "one attempt" (stacks; reset to a world; the world's clock instead of `SIMS_TODAY`);
  - the tasks (`solution.py`, `worlds.json`);
  - what gets recorded (`batches/`, the world of each attempt);
  - where we are, the map, the commands.
- `docs/03-trajectory-framework-plan.md`:
  - Phase 3 done, with what it built and what changed from the plan;
  - the isolation principle reworded (one stack per attempt at a time);
  - the verifier principle widened: the gates run on every world, with a reference solution (D16);
  - what is carried forward;
  - a change-log line.
- `CLAUDE.md`'s code layout: the new modules, `envs/<env>/worlds/` and `envs/calendar/`.
- `notes/notes05.md` complete.
- This file deleted.

**Check:** the *Phase 3 is done when* list, all ticked.

**Result:**

---

## Out of scope (and where it goes)

- **The Foundry UI:** Phase 2.5, deferred. Phase 3 stays in the terminal.
- **Phase 4:**
  - a spending cap across a batch;
  - token counts in the student's tokenizer;
  - fuller student profiles.

  Phase 3 shows each batch's token totals and keeps the per-attempt budget.
- **Phase 5:**
  - more apps;
  - multi-app tasks;
  - the task factory, and with it what 3.4 left out of the gate (each also listed in `docs/deferred.md`):
    - prompts with slots for items, not only dates;
    - near misses generated by changing the reference solution's steps;
    - a "hacker" agent that tries to PASS without doing the task;
    - a second model writing the reference solution from the prompt alone;
  - closing the runner's way to the Mac's published ports, needed before the first `exec` task. Phase 3 adds no
    `exec` task.
- **Other doors (a browser on the app's page, bash):** designed for, not built. The rules they must follow are in
  `notes/notes05.md` §2.3.
- **Phase 7:** turning attempts into training examples.
- **Not planned:** tasks answered only in words ("what is due tomorrow?"). The verifier reads the world, not the
  answer, so they can't be checked.
- **Running on a Linux server:** nothing in the design prevents it, but Phase 3 runs on the Mac.

## Things to watch

- **Your review time is the long pole.** About 17 new verifiers. Groups of 3–4, each with its gates and teacher
  runs ready, keep each review short.
- **The Mac's capacity.** 4 stacks are about 20 containers, plus runners and proxies. The pilot measures it, and
  the parallel setting stays where the Mac copes.
- **Bitdeer:**
  - Its limit on requests at once is unknown. The runner retries a 429 twice, then the attempt is INFRA, and the
    batch retries it once.
  - todo/001 uses about 7K tokens per attempt. Longer tasks will use more, and the report shows the total.
  - docs/03 puts checking the terms for training on GLM outputs in Phase 4. It is worth doing before 3.7 pays for
    data.
- **Editing during a batch.**
  - Control loads verifiers fresh on every call, so editing a task while a batch runs changes verdicts mid-batch.
    Since 3.3 an attempt whose task changed while it ran is INFRA, and the report gives each version its own row.
    The report warns about it.
  - A changed env makes its stacks stale, and the batch stops.
  - Rule: don't edit tasks or envs while a batch runs.
- **`worlds.json` goes stale** when anything that changes verdicts changes:
  - the task;
  - its `solution.py`;
  - `src/sims/verify`;
  - the env's db, worlds, backend, MCP server, control or `verify.toml`.

  `foundry gate --stale` brings them up to date, and a batch refuses a stale one.
- **Your review now includes the worlds:** the word lists and a few worlds of each app (3.4c, 3.5), besides the
  verifiers.
- **Tasks that are too alike.** The design table is there to keep the set varied.

---

## Appendix A: the to-do tasks (D10)

Agreed on 2026-12-10, redrafted from the first draft for the grown app (tags, subtasks, reminders) and for worlds.
What each task needs, not its final wording: prompts, verifiers and solutions are written in 3.4e. `{…}` is a date
slot (3.4e), shown as it renders on w000 (today is Thursday 2026-12-03, 10:00).

| # | Prompt (draft) | Skill | Tools it needs | Item it names | Situations it needs (traps) |
|---|---|---|---|---|---|
| 002 | Add "Call the plumber" to my Home list, due {+8d} (Friday 11 December), high priority, tagged phone, with a reminder at 9am that day. | create with exact fields | create_task | — | none. Traps: wrong list, wrong date, reminder on the wrong day, a different tag spelling, duplicates (D7) |
| 003 | Push every overdue task back one week from its current due date. | date arithmetic per task, across lists | list_tasks, update_task | — | overdue open tasks in ≥2 lists. Traps: overdue but done; due today; "a week from today" |
| 004 | Delete every finished task in my Errands list. | delete by a rule, with cascade | list_tasks, delete_task | — | a done Errands task, ideally with subtasks. Traps: done tasks in other lists; an open Errands task whose subtasks are all done |
| 005 | Move the birthday gift task to my Home list and give it a subtask "Wrap it". | find by description, then two kinds of change | list_tasks, update_task, add_subtask | the birthday gift task | that task is not in Home. Traps: creating a new task; the subtask on the wrong task (D7) |
| 006 | Take the urgent tag off every task I've already finished. | tags by a rule | list_tasks (tag filter), remove_tags | — | done tasks tagged urgent. Traps: open urgent tasks; the other tags of done tasks |
| 007 | The ticket number in my dry-cleaning note has its last two digits the wrong way round. Fix it. | read a note, then edit it exactly | list_tasks or get_task, update_task | the dry-cleaning task | a ticket whose last two digits differ. Traps: rewriting the rest of the note; swapping the wrong digits |
| 008 | I didn't return the library books after all: reopen that task and make it due {next saturday} (Saturday 5 December). | reopen and edit | list_tasks, reopen_task, update_task | the library-books task | that task is done. Traps: a new task instead of reopening; reopening its subtasks too |
| 009 | Any open task whose subtasks are all ticked off: mark the task itself done. | read subtasks, then a rule | list_tasks (subtask counts), complete_task | — | an open task with all subtasks done. Traps: some subtasks open; no subtasks at all |
| 010 | For every open task due tomorrow, set a reminder for 8am tomorrow. | reminders, with times | list_tasks, update_task | — | an open task due tomorrow. Traps: done and due tomorrow; due today; an existing reminder at another time |
| 011 | Long task: a weekly review over every list, sized so a run must summarise at the student's 32K window. | many steps; summaries | only the tools above | — | worlds with 30+ tasks, from the generator. Designed last in 3.4e; may move if the sizing doesn't work |

Dropped from the first draft because they repeat other tasks' skills: the date window, removing due dates by list
and priority, and three creates at once.

Since 3.4e (owner, 2026-12-11): "Tools it needs" is what a task uses, not what it offers; every task from 002 offers
all 14 tools. Where 003 or 008 moves a due date, a reminder may stay or move with it.

**What w000 gains** for these tasks' hand gates. todo/001's answer stays tasks 5 and 6: no existing task's list,
due date or done flag changes.
- `sims_world`: `('w000', '2026-12-03 10:00')`.
- Tags: 1 finance, urgent · 2 meeting · 3 (done) urgent · 5 bills · 6 repair · 7 (done) safety, urgent ·
  9 phone, repair · 12 shopping · 14 bills, urgent.
- Subtasks:
  - 2: two done, one open;
  - 7 (done): one, done;
  - 13 (done): two, done;
  - 14: one done, one open;
  - 15 (open): two, both done (009's target).
- Reminders: 5 at 2026-11-28 09:00 · 12 at 2026-12-09 18:00 · 14 at 2026-12-18 09:00.
- Task 11's note becomes "Ticket 4471. Two shirts and a coat."
- New tasks, all due tomorrow (2026-12-04):
  - 16: Work, open, reminder 2026-12-04 17:00;
  - 17: Errands, done;
  - 18: Home, open, low priority (not overdue, so todo/001 is unaffected).

---

## Change log

| Date | Change |
|---|---|
| 2026-12-09 | First version, for your review: sub-phases 3.0–3.9, decisions D1–D15 with recommendations, a draft to-do task list |
| 2026-12-10 | 3.0 closed; D1 decided (the real host). 3.7's "the platform line, as decided" needs no work |
| 2026-12-10 | D2 (reuse a pool) and D3 (Docker picks ports) decided; 3.1 closed. Added beyond the plan: SIGTERM handled as Ctrl-C, and a sweep of leftover runner containers before each attempt (a SIGKILLed run frees the lock but not its containers) |
| 2026-12-10 | D4 (`--parallel` 4, counted over every env) and D5 (retry INFRA once) decided; one K per batch. 3.2 closed. `foundry run` gains `--batch`, `--attempt-id` and `--image`, and a busy stack now exits 4 (3.1 had it at 1) |
| 2026-12-10 | 3.3 closed. Added from the owner: the task check (a task edited during an attempt makes it INFRA). The report keeps a task's versions in separate rows; `review.md` is never written over |
| 2026-12-10 | 3.4 rebuilt after research and discussion (`notes/notes05.md` §2): split into 3.4a–3.4e (the app grows, world mechanics, the generator, the gate, the tasks). D6 (worlds), D9 (enrich, then freeze), D16 (gate rules) and D17 (no difficulty levels) decided, D15 in part ("today" with a time varies per world); D18 added; D10 moved to 3.4a, D7 and D8 to 3.4e. Found in review: the runner required the env's tools to equal the task's, which 3.4a changes. Moved into 3.4a from `docs/deferred.md`: `src/sims/verify` in a stack's stamp. 3.5 and 3.6 follow the same design (the template first, the calendar's worlds); 3.7 adds the report's split over worlds |
| 2026-12-10 | 3.4a started. D10 (Appendix A redrafted: todo/002–011, the w000 additions, what the generator must place) and D18 (the data model and 14 tools; the page shows the new fields but doesn't edit them; task timestamps stay real time and hidden) decided |
| 2026-12-10 | 3.4a: the page now does everything the tools can (create with every field; tags, reminders, subtasks; filters by status, priority and tag), at the owner's request; the deferred item for it is removed |
| 2026-12-10 | 3.4a: the page redesigned at the owner's request: a top bar with the clock and New task (a dialog), a filter bar, read-only rows that open a task details panel, the activity column kept |
| 2026-12-10 | 3.4a closed, after the owner looked at the page |
| 2026-12-10 | 3.4b closed. Changed from the plan: `world.clock`, not `world.now` (the name was taken by `world.now(table)`); the spec's time is a `time` field beside `today`; the template's world mechanics moved here from 3.5 (owner); a world the app reports that isn't the one reset to is INFRA |
| 2026-12-10 | 3.4c started. Owner: every third world large (30–40 tasks, for todo/011), and a `foundry reset` command to load a world without running a model |
| 2026-12-10 | 3.4c built, waiting for the owner's review. Beyond the plan: choices from sha256 (not `random`), whole-task word-list entries, situations placed where chance missed them, every weekday 7 times, a reminder's year on the page, `check_world` takes the env. 3.4d: `worlds.json` should hash only `wNNN.sql` |
| 2026-12-11 | 3.4c closed, after the owner reviewed the word lists and three worlds. 3.4d started. Owner: a rule 3 flag blocks the task until resolved; an untouched world that PASSes stops the gate (never left out quietly) |
| 2026-12-11 | 3.4d closed. Changed from the plan: no hand-gates-off switch (rules 1 and 2 are reported apart); `gates.json` in `worlds.json`'s inputs; `GATE_VERSION`; rule 2 also stops when U FAILs with a setup error but the reference PASSes, and when a wrong solution FAILs with a setup error; the gate waits for the health door after claiming a stack. Added: `stacks.claim()`, `foundry batch run --world-seed`, a world column in the report |
| 2026-12-11 | D8 decided (owner): an untouched world that PASSes is a gate warning, not a stop. The world is used and marked `alreadyDone` (in `worlds.json` and on batch entries); w000's start case warns too. `GATE_VERSION` 2; todo/001 gated again |
| 2026-12-11 | 3.4e started. D7 decided (normalise, then exact, opt-in per field). Owner: a reminder may stay or move with a moved due date (003, 008); new tasks offer all 14 tools; delivered in groups (002, 005, 008 · 003, 004, 006 · 007, 009, 010 · 011) |
