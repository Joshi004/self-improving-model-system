# Notes 05: Phase 3 (stacks, batches and the first task set)

Phase 3's notes. Each section is added as its sub-phase closes (see `docs/implementation/phase-3.md`); §2 was
written when 3.4 was planned, and 3.4's results are added to it when it closes.

## 1. The platform line (sub-phase 3.0)

2026-12-10. What the harness's `platform` setting controls, how others handle the OS in agent prompts and
training data, and the decision (D1).

### 1.1 Two different "platforms" in the harness

Read at the harness pin `9f36786d`. The harness keeps two separate things apart.

**The declared platform**: the `platform` option of `new Harness({ platform })`. It defaults to the real OS
(`os.platform()`, through `SkillsHost._currentPlatform()` in `lib/skills-host/index.ts`). It decides only what the
model is told and offered:

| Use | Where | What it does |
|---|---|---|
| The prompt line | `lib/prompt.ts` (`PLATFORM_LABELS`, `systemPromptParts`) | "You run on macOS / Linux / Windows / iOS / Android." Added in `1f3817cb` (Oct 2026, QVAC-26426): without it a model assumed a Mac and suggested `osascript` or `icalBuddy` on Linux. An unknown value prints no line. |
| Which skills are offered | `lib/skills-host/index.ts`, `lib/tools/skills/catalog-loader.ts`, `skill-state.ts` (`supportsPlatform`) | Each skill's front matter lists its platforms; a skill not listed for the platform is not offered. A skill with no list is offered nowhere; overlay (user) skills default to all five. |
| Skill readiness | `lib/tools/skills/catalog.ts`, `bin-check.ts`, `skill-state.ts` | Version and credential probes run only for skills the platform allows; on `win32` a required program is also looked for as `.exe`, `.cmd`, `.bat`. The search itself uses the real `PATH`. |
| Plumbing that carries it | `lib/harness.ts`, `lib/residency/`, `lib/capabilities/completion-engine/` (`loop.ts`, `actors/preparing.ts`), `lib/agent/resolve.ts`, `lib/contract/agent.ts`, `lib/capabilities/agent-ports.ts` | Passes the declared platform from the harness to the prompt builder on every turn. |
| Reporting | `lib/connect.ts`, `lib/serve/skills.ts`, `lib/serve/requests.ts`, `schema/harness.ts`, `spec/` | Lists each skill's platforms to the host app. |

The bundled skills (`@qvac/skills`, 22 of them):
- macOS only: `apple-notes`, `apple-reminders`;
- all five platforms: `diagrams`, `excel`, `github`, `notion`, `pdf`, `presentations`, `spotify`, `weather`, `word`;
- desktop only (macOS, Linux, Windows): the rest, among them the Google skills, `gmail`, `asana`, `browser`,
  `obsidian`.

**The real platform**: `process.platform` / `os.platform()`. Whatever the option says, the real OS decides:

| Use | Where |
|---|---|
| How `exec` starts processes (process groups off on Windows) | `lib/tools/exec/runner.ts` (takes an optional override that nothing in the harness passes), `bare-runtime.ts` |
| The environment a command gets (Windows and Linux extras; Homebrew on `PATH` on macOS) | `lib/helpers/spawn-path.ts` |
| The sandboxes (Seatbelt, bubblewrap, AppContainer), each refusing to start on another OS | `plugins/sandbox-macos`, `sandbox-linux`, `sandbox-windows` |
| Case-insensitive paths on macOS and Windows | `lib/tools/fs/scope.ts` |
| Hardware and memory reads, the capability profile, GPU choice, Android CPU and KV-cache settings, the OpenCL cache | `lib/harness.ts` (`PlatformReads`), `lib/hardware/`, `lib/models/` |
| Where the SDK keeps its files; a Metal setting on macOS | `lib/sdk-storage.ts` |
| Plugin internals (LSP, Obsidian, music, external agents, command hooks) | `plugins/*` |

The rest of the grep hits are tests, `bench/` and examples.

So the harness picks the tools from the declared platform, and the model is told the platform so it does not reach
for another machine's commands. Declaring a platform that is not the real one gives a mismatch: in a Linux
container, `platform: 'darwin'` would offer `apple-notes` and say "macOS", and then `osascript` would not exist.

**Foundry today:** the runner builds `new Harness()` with no options (`foundry/runner/attempt.ts`) and offers no
skills. So the declared platform is the real one: "Linux" in the runner's container, "macOS" under `--host`. Its only
effect today is the prompt line. The runner records `process.platform` in its `runner start` event.

### 1.2 How others handle it

From a survey of harness source code and papers (2026-12-10).

**Harnesses tell the model the real OS. None fakes it or varies it.**
- Claude Code: an environment block (`Platform`, `Shell`, `OS Version`); a PowerShell tool on Windows.
- Codex CLI: `<environment_context>` with the shell and its version; extra Windows rules in the shell tool.
- Gemini CLI: "My operating system is: …"; the shell tool runs `powershell.exe` on Windows, `bash -c` elsewhere.
- Cline, Goose, Aider, mini-swe-agent: an OS or shell line, and OS-specific command advice. Cline's source warns
  that a model's bash habits under Windows `cmd` can hand `rmdir /s /q` the root of the drive.
- OpenHands: a different terminal tool description and backend on Windows.

**Trajectory datasets.**
- Terminal and coding data is Linux only, and the gap is accepted: NVIDIA Nemotron-Terminal (arXiv 2602.21193),
  the SWE datasets, DeepSeek-V4.1-Flash (arXiv 2609.19969: "all scaffolds run in Linux task containers").
- GUI agents that must work on several OSes collect real data on each: ScaleCUA (arXiv 2509.15221), OS-Atlas,
  UI-TARS. ScaleCUA still reports weaker macOS results.
- Robustness comes from varying what does not change the answer: Kimi K2 (arXiv 2507.20534) varies system prompts
  and tool sets; MiniMax M2 trains against changes in the system prompt, the tools and the environment after its
  scores fell when the scaffold changed; Simia-SFT (arXiv 2511.01824) edits system prompts to match the deployment
  environment.

**Cross-platform evidence.** GPT-4o: 84% on Bash against 64% on PowerShell, zero-shot (arXiv 2405.06807). Models
fine-tuned on one scaffold drop on others (arXiv 2608.06113). No published study trains on Linux shell data and
tests on Windows, or compares keeping the OS line with removing it.

### 1.3 What it means for SIMS

Whether a different OS line would spoil a trajectory depends on whether anything in the task depends on the OS:
- **MCP-only tasks** (the to-do app, the calendar): the env's MCP server behaves the same whatever the line says.
  The line changes nothing in the trajectory.
- **`exec`, file and OS-specific skill tasks** (later phases): the trajectory depends on the real machine. The line
  must be true, or the data is wrong.

### 1.4 Decision (D1)

Decided by the owner on 2026-12-10: **the line states the real host the attempt ran on.** The harness's default is
kept: no `platform` option is passed, and the harness is not changed.
- Container attempts say Linux; `--host` attempts (the local student in 3.7) say macOS. Each attempt's log records
  it.
- Nothing to build: this is today's behaviour.
- Later, if the student needs other OSes in its data, they come from running on those OSes for real (a Windows
  machine or VM), with each trajectory tagged by its OS, and the student evaluated on each OS apart.
- Considered and not taken now: declaring the student's deployment platforms, varied across attempts. It would be
  sound for MCP-only tasks, but not for later task kinds, and it can be revisited before Phase 7 builds training
  data.

## 2. Start states and task checks (design for 3.4)

2026-12-10. Why one seed per app is not enough, how others vary start states and check their tasks, what SIMS
does about it (worlds, reference and wrong solutions, the gate), and the decisions (D6, D9, D15, D16, D17).

### 2.1 Where we started

- **One seed per app.** `envs/todo/db/seed.sql` holds 15 tasks with fixed ids and dates, and every reset loads it.
  Every attempt of every task starts from the same rows.
- **One date.** "Today" is `SIMS_TODAY` = 2026-12-03, read once by the backend and by control. The runner stamps
  every prompt "Thursday 2026-12-03 10:00:00".
- **Gates tied to the seed.** todo/001's `gates.json` sends steps with fixed ids (5, 6, 7, 9) through the backend
  API, so its gates can only run on this seed.
- **The runner's exact tool match.** The bridge requires the env's tools to equal the task's allowlist
  (`foundry/runner/bridge.ts`), so the env can't offer a tool that some task doesn't list.

Two risks follow:
- **For training data:** a student trained on many trajectories that start from the same rows and the same date
  can learn the rows (the ids, which task is overdue) and the date, instead of looking them up. Looking them up is
  what tasks like todo/001 are meant to teach.
- **For verifiers:** a verifier mistake that the one seed happens not to expose passes every gate. todo/001's gates
  catch "due today counts as overdue" only because the seed has a Home task due today.

### 2.2 How others handle it

From papers read on 2026-12-10. Each number below was checked against the paper's text.

**Start states.**
- **Hand-written generators that vary a base state.** AppWorld (arXiv 2407.18901): each task's database is "a
  task-specific copy of Base DB suitably modified", made by a scenario generator with Setup, Evaluation and Solution
  programs, and "we ensure that Setup-generated tasks pass Evaluation when running its Validation Solution"; 750
  tasks. Its evaluation checks the expected changes and "collateral damage", with some changes explicitly allowed.
  WorkArena (arXiv 2403.07718): human-designed templates filled with pre-defined values, 19,912 task instances; a
  task can implement an oracle, `cheat()`.
- **Tasks composed from parts.** τ²-bench (arXiv 2506.07982) builds its telecom tasks from subtasks, each with
  initialisation, solution and assertion functions: 2,285 combinations, subsampled to 114. "We also verify that the
  task is not resolved until all solution functions are applied."
- **Start states written by an LLM, then checked by running something.**
  - Agent World Model (arXiv 2602.10090): an LLM writes each environment's SQLite schema and data; 1,000
    environments and 10,000 tasks.
  - EnvScaler (arXiv 2601.05808): an LLM generates each scenario's initial state; 191 environments kept of 266.
  - ScaleEnv (arXiv 2602.06820): the state is built per task, and the task's tool chain is executed on it "to ensure
    task feasibility"; then distractor records are added.
  - DeepSeek-V3.2 (arXiv 2512.02556): an agent proposes a task on the current database "along with its solution and
    verification functions". The solution "cannot call other functions or directly access the database, ensuring
    the task can only be solved through the tool interface". Only tasks with non-zero pass@100 are kept: 1,827
    environments, 4,417 tasks.
- **Procedural.** RandomWorld (arXiv 2506.11045) generates tools and tasks by code and discards the environments an
  LLM could not solve (about 60% kept). It calls AppWorld's 750 hand-written tasks "severely limited".
- In every case the start state is made first and checked (by a solution, an execution or a pass rate) before an
  agent is trained or measured on it. None of these generates a start state during an attempt.

**Evidence that one start state hurts.** It is thin, and none of it is about one database in a tool-use app:
- Agent World Model: "Training on 10 environments leads to severe performance degradation, likely due to
  overfitting to the limited distribution"; 100 and then 526 environments improved results.
- ScaleEnv: "restricting the agent to the minimal environment state encourages overfitting".
- SWE-smith (arXiv 2504.21798): an "approximately logarithmic relation" between performance and the number of
  repositories, and at most 3 trajectories per task instance, because more of the easier ones degraded the model.
- The closest measured case is about checking, not memorising. "Single-Database Rewards Are Hackable" (arXiv
  2611.34363, text-to-SQL): 29.2% of realistic buggy queries pass a check on one database with 50 customers, against
  0.8% at 500. Checking on hidden generated copies cut rewarded hacks from 54.1% to 1.9%, and rejected none of 2,847
  correct queries.
- We found no study that compares one fixed start state with varied ones for tool-use agents.

**Tasks that pass without being done, and verifiers that let things through.**
- "Establishing Best Practices for Building Rigorous Agentic Benchmarks" (arXiv 2507.02825): an agent that returns
  empty responses scores 38% on τ-bench's airline tasks, because for those tasks success is defined as leaving the
  environment unchanged. Its checklist asks for an automatic oracle solver, and for isolating the agent from the
  ground truth.
- "Finding Side-Effect Loopholes in AppWorld and WorkArena Verifiers" (arXiv 2610.09142): correct runs edited to
  make an extra change still passed. AppWorld's tests passed a duplicate write in all six tasks of two templates;
  WorkArena passed all 36 runs that filled an unrequested field. Planted omissions and wrong values were caught.
- "Hardening Agent Benchmarks with Adversarial Hacker-Fixer Loops" (arXiv 2606.08960): 323 of 1,968 terminal tasks
  (16%) could be hacked from the task description alone. A loop of a hacker model and a fixer brought the attack
  rate on a held-out set of known exploits from 62% to 0%.
- Reward Hacking Benchmark (arXiv 2605.02964): hardening the environment (randomised intermediate outputs, explicit
  step verification, hardened evaluation boundaries, less file access) cut exploits from 6.5% to 0.8%, with task
  success unchanged (83.2% against 82.8%).
- ARE (arXiv 2509.17158): during RL the agent learned "to embed strings representing increasingly complex code in
  write tool calls" to fool an LLM judge; a task-agnostic style check fixed it. ScaleEnv avoids LLM judges for this
  reason and checks the final database by rules, as SIMS does.

### 2.3 What it means for SIMS

**Worlds.**
- A world is one start state of an env: every row a reset loads, with the world's own date and time (a `sims_world`
  table). It is a file, `envs/<env>/worlds/wNNN.sql`.
- `w000` is hand-written: today's seed, grown in 3.4a without changing todo/001's answer. The others come from the
  env's generator. The generator is code the env owns, so, like the env, it is the owner's. From a world number it
  always makes the same world, and its output is committed, so a world changes only through a visible diff.
- The generator varies what doesn't change a task's meaning:
  - ids;
  - titles and notes, from word lists the owner reviews;
  - how many tasks each list has;
  - due dates, relative to the world's today, and the date and time themselves;
  - done, priority, tags, subtasks, reminders.

  List names stay fixed, because the tools name them.
- Situations such as "due today" happen by chance. So some worlds have no trap for a given task, as in real use.
  They stay usable, with a label.
- Worlds are not made at run time, and not by an LLM. A world made during an attempt could not be checked or
  repeated, and nothing would tell us whether the task was already done in it. An LLM may write the word lists;
  code assembles the worlds.

**Reference and wrong solutions.** Each task gets a `solution.py`:
- `solve(tools)` is the reference solution. It is a short program that does the task through the task's allowed
  MCP tools, the model's own interface, and decides what to do from what the tools return, so it works on any
  world. When it PASSes on a world, that shows two things: the task can be done with the tools the model is
  offered, and the verifier agrees with a correct solution. AppWorld's Solution programs, WorkArena's `cheat()`,
  τ²-bench's solution functions and DeepSeek-V3.2's tools-only solutions are the same idea.
- `wrong_<trap>(tools)` functions are plausible misreadings of the prompt, written the same way. For todo/001: "due
  today counts as overdue", and "any list, not only Home".
  - Where a wrong solution FAILs, the world has that trap. Where it PASSes, the world can't tell that misreading
    from the right reading.
  - The comparison is by end state, so a misreading that changes nothing drops out by itself. Completing a task
    that is already done is an example.
- The same author writes the verifier and the solutions, so both can share one misunderstanding of the prompt. The
  teacher's quick batch reads the prompt fresh, and the owner reviews. A second model writing the reference from
  the prompt alone is left for the Phase 5 task factory.

**The gate (D16).** `foundry gate` runs a task's hand gates on w000. Then, on every world:
1. reset;
2. verify the untouched world;
3. run the reference;
4. verify;
5. then each wrong solution the same way.

It writes `worlds.json`:
- the worlds the task may use, and those left out and why;
- the traps of each world;
- flags for the owner;
- the hashes it was computed from.

Batches pick each attempt's world from it.

**Later doors.** The design holds for a browser on the app's page and for bash, without building either now:
1. The verifier reads the world through control, never through the model's channel, so it doesn't matter which
   door the model used.
2. A world is everything reset restores. For file or bash tasks that later includes the files in `/workspace`.
3. The env defines its doors and freezes them, as with the MCP tools. For the page, every backend action is also
   available in the page; for bash, it is what the container offers. Tasks choose among them (`doors:` in
   `task.yaml`).
4. What the model can reach is set by the network, not by trust:
   - the database and control stay off the agent network;
   - the backend gets a token before the first `exec` task (already planned for Phase 5);
   - task files, solutions and worlds are never mounted into the runner.
5. A reference solution for a page task goes through the backend API, because scripted clicking breaks easily.
   Whether the page can do the task is covered by rule 3 and by the teacher's runs.

### 2.4 Decisions

Decided by the owner on 2026-12-10:
- **D6, start states:** many worlds per env, made ahead of time by its generator. Each task lists the worlds it
  fits. Traps are labels, not filters.
- **D9, tools:** the to-do app gains reopen, tags, subtasks and reminders with a time, and then its tool list is
  frozen. In Phase 3 a missing tool can still be added with the owner's OK. A later task pipeline never adds tools.
- **D15, in part:** dates relative to the world's today, and today with a time, varying per world.
- **D16, gate rules:**
  1. The hand gates pass on w000.
  2. On every world a task uses, the untouched world FAILs and the reference PASSes.
     - A world is left out quietly only when every reason the reference FAILs is a `setup error`.
     - A `missing:` or `unexpected:` reason stops the gate for the owner.
  3. Wrong solutions label traps, and one that PASSes on every world is flagged.
  4. At least 10 usable worlds out of 50.
- **D17:** no difficulty levels. Pass rates per task × model take their place.

Considered and not taken now:
- start states made by an LLM at run time (above);
- per-task setup steps that add the rows a task needs, as AppWorld does: kept as a fallback for a task that needs
  something rare;
- for the Phase 5 task factory:
  - near misses generated by changing the reference's steps;
  - a hacker model that tries to PASS without doing the task;
  - a second model writing the reference;
  - prompt slots for items as well as dates.

## 3. The to-do task set (sub-phase 3.4e)

2026-12-11. The design table: one row per task, so the set stays varied and each task tests one skill. Kept up to
date while the tasks are written; the final prompts are in each `task.yaml`, the answer keys in each `task.md`. No
difficulty column (D17): pass rates per task × model take its place.

Every task from todo/002 offers all 14 tools (owner, 2026-12-11). "Uses" is what a right answer needs.

| Task | Skill | Steps of a right answer | Items it names | Slots | Uses | Traps (`wrong_*`) |
|---|---|---|---|---|---|---|
| 001 | filter by list and date | list Home's open tasks; complete those due before today | — | — | list_tasks, complete_task | `due_today_counts`, `any_list` |
| 002 | create with exact fields | one create with list, date, priority, tag and reminder | — | `{+8d}` | create_task | `list`, `reminder_today`, `twice`, `tag` |
| 003 | date arithmetic per task | list overdue open tasks in every list; move each due date a week on (a reminder may stay or move with it) | — | — | list_tasks, update_task | `moves_done`, `moves_due_today`, `week_from_today` |
| 004 | delete by a rule | list Errands' done tasks; delete each (their subtasks go with them) | — | — | list_tasks, delete_task | `any_list`, `all_steps_done` |
| 005 | find by description, two kinds of change | find the birthday gift task; move it to Home; add a subtask | the birthday gift task | — | list_tasks, update_task, add_subtask | `new_task`, `subtask_only` |
| 006 | tags by a rule | list done tasks tagged urgent; remove that one tag from each | — | — | list_tasks, remove_tags | `open_too`, `all_tags` |
| 007 | read a note, edit it exactly | find the dry-cleaning task; swap the ticket's last two digits; keep the rest of the note | the dry-cleaning task | — | list_tasks or get_task, update_task | `first_two`, `rewrites_note` |
| 008 | reopen and edit | find the library-books task; reopen it; set its due date (a reminder may stay or move with it) | the library-books task | `{next saturday}` | list_tasks, reopen_task, update_task | `new_task`, `reopens_subtasks` |
| 009 | read subtasks, then a rule | list open tasks with subtasks; complete those whose subtasks are all done | — | — | list_tasks, complete_task | `some_done`, `no_subtasks` |
| 010 | reminders with times | list open tasks due tomorrow; set each one's reminder to 08:00 tomorrow | — | — | list_tasks, update_task | `done_too`, `due_today`, `skips_existing` |
| 011 | many steps; summaries | designed last (a weekly review over every list, on the 16 large worlds) | — | — | — | — |

How the set varies, besides the skill of each task:
- **per world:** ids, titles, notes, list sizes (12–40 tasks), dates, and the day and time of today. So the right
  actions differ from world to world, and a model has to read the data.
- **traps per world:** most traps come by chance, so some worlds have them and some don't. Each attempt records
  its world's traps (`worlds.json`, batch entries).
- **dates in prompts:** a slot reads differently on every world ("Friday 11 December").
- **not varied yet:** the wording of a prompt, apart from its dates. Paraphrases and slots for items wait for the
  Phase 5 task factory (`docs/deferred.md`).
