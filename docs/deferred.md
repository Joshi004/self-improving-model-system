# Deferred work

Rough notes of what we chose not to do yet, so it isn't forgotten. One line per item is enough when it is added;
detail it when the item is picked up.

**What goes here:** anything deferred with no phase of its own, or pushed out of the phase it came up in, and known
gaps we have decided to live with for now. Work already planned in a later phase stays in
`docs/03-trajectory-framework-plan.md`, not here.

**How to use it:**
- Add a line when something is deferred: what, why, when to look again, and where and when it came up.
- When an item is picked up, move it into the plan (`docs/03`, or the phase's file in `docs/implementation/`) and
  delete it here.
- At the start of each phase, read this list for items that now belong in it.

---

## Foundry (control, runner, tooling)

| Item | Why deferred | Look again when | From |
|---|---|---|---|
| **The Foundry UI** (Phase 2.5): an attempt list, a reader, a live view, runs and hand reviews from a browser. The plan is kept in `docs/implementation/phase-2.5.md`. | We stay with the CLI for now. | Reading attempts in the terminal becomes the bottleneck (Phase 3.8's hand review is the first test). | 2026-12-09, docs/03 |
| **Running on a Linux server.** Nothing in the design ties Foundry to the Mac. | Phase 3 runs on the Mac. | Batches outgrow the Mac. | 2026-12-09, phase-3.md |
| **A compose healthcheck for the env's MCP service.** Right after a stack (re)starts, its MCP server can refuse connections for a moment; `foundry gate` waits for the health door (up to 30 s), but a batch's first attempt on a freshly started stack doesn't (3.4d's quick batch didn't hit it). | Not seen in a batch yet. | An attempt on a just-started stack is INFRA with `mcp down`. | 2026-12-11, 3.4d |

## Environments

| Item | Why deferred | Look again when | From |
|---|---|---|---|
| **Users.** Today an app has one owner (the person the model works for) and no accounts. | Not needed for single-user tasks. | A task needs other people to act or to have their own data. Everything in the next three rows depends on this. | 2026-12-10, calendar design (3.5) |
| **Calendar: other people's calendars.** For example "find a time when Ana and I are both free". | Needs users. In 3.5, attendees are names from a fixed directory, nothing more. | With users. | 2026-12-10, calendar design (3.5) |
| **Calendar: invitations, RSVPs, reminders, notifications.** | Needs users. | With users. | 2026-12-10, calendar design (3.5) |
| **More than one time zone.** One zone for each whole world. | Time-zone conversion adds a source of mistakes without adding a skill Phase 3 needs. | A task type is about travel or people in other zones. | 2026-12-10, calendar design (3.5) |
| **Calendar: harder recurrence.** For example "this and all later occurrences" edits, monthly or yearly rules. Whether 3.5 has recurrence at all, and how much, is still being decided. | Harder to store and verify exactly. | When 3.5's recurrence is decided, and again in Phase 5. | 2026-12-10, calendar design (3.5) |
| **To-do: recurring tasks** (completing one creates the next). | Harder to define and verify exactly; 3.4a adds tags, subtasks and reminders instead. | Phase 5, or when a task type needs repetition. | 2026-12-10, 3.4 planning |
| **World variety beyond one generator's rules.** All 49 generated to-do worlds come from one set of rules and word lists (38 entries a list), so they share patterns a student could learn: the dry-cleaning task is always in Errands or Home, every ticket note reads "Ticket NNNN. …", large worlds reuse half a list's titles. | More wordings and longer word lists reduce it; removing it needs worlds from more than one source (other generators, or worlds an LLM writes and the gate checks). | Hand review (3.8) or later trajectories show the model leaning on such patterns, or Phase 5's task factory. | 2026-12-10, 3.4c |
| **Worlds with other list names.** Every to-do world keeps Work, Home and Errands. | The tool descriptions name the lists; other names would need a tool that lists them, and prompts that name a list would need slots. | If trajectories show the model relying on the three names, or in Phase 5. | 2026-12-10, 3.4 planning |

## Tasks

| Item | Why deferred | Look again when | From |
|---|---|---|---|
| **Tasks answered only in words** ("what is due tomorrow?"). | The verifier reads the world, not the answer, so they can't be checked. | A way to check answers is designed. | 2026-12-09, phase-3.md |
| **Prompt slots for items**, not only dates: a prompt that names a task picked per world. | Phase 3's prompts name fixed items, and the generator places them in most worlds. | The Phase 5 task factory. | 2026-12-10, 3.4 planning |
| **Prompt paraphrases:** several wordings of one task's prompt. | Each task has one wording, apart from its date slots (3.4e), so a student could learn the wording; the worlds already vary the data and the dates. | The Phase 5 task factory, with the item slots. | 2026-12-11, 3.4e |
| **Near misses generated from the reference solution** (drop one of its changes; add a change to a trap row; change a value), as in arXiv 2610.09142. | Hand gates and wrong solutions cover Phase 3's tasks. | The Phase 5 task factory. | 2026-12-10, 3.4 planning |
| **A hacker model** that tries to PASS a task without doing it, and a fixer (arXiv 2606.08960). | Phase 3's tasks are few and hand-reviewed. | The Phase 5 task factory. | 2026-12-10, 3.4 planning |
| **A second model writing the reference solution** from the prompt alone, so the verifier and the reference don't share one author's misreading. | The teacher's quick batch and the owner's review catch it for Phase 3's tasks. | The Phase 5 task factory. | 2026-12-10, 3.4 planning |
| **Per-task setup steps:** a task adds to a world the rows it needs (AppWorld's way). | The generated worlds and the gate cover Phase 3's tasks. | A task needs something too rare in the worlds. | 2026-12-10, 3.4 planning |

## Doors and outside access (also listed under *Later* in docs/03)

Any new door follows the rules in `notes/notes05.md` §2.3 (2026-12-10): the verifier reads the world through
control, a world is everything reset restores, the env defines and freezes its doors, and the network decides what
the model can reach.

| Item | Why deferred | Look again when | From |
|---|---|---|---|
| **Browser-as-text door:** a browser MCP on the same apps. | MCP comes first. | After the task factory (Phase 5). | docs/03, *Later* |
| **Screen door:** screenshots and clicks. | Needs a vision student and a qvac-harness plugin. | There is a vision student. | docs/03, *Later* |
| **Real off-the-shelf software as environments.** | Our own apps are cheaper to verify. | After the environment factory (Phase 6). | docs/03, *Later* |
| **Web tools** (`web_search`, `web_fetch`): live web or a frozen copy. | Live results change from day to day. | A task type needs them. | 2026-12-09, Phase 2, carried forward |
