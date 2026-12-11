# todo/008: reopen the library-books task with a new due date

**Prompt given to the agent** (the source is `task.yaml`, with the doors, the tool allowlist and the run settings):

> I didn't return the library books after all: reopen that task and make it due {next saturday}.

`{next saturday}` is a date slot: the first Saturday strictly after the world's today, filled by Foundry after reset
(`src/sims/verify/dates.py`). On w000 (Thursday 2026-12-03) the model reads "make it due Saturday 5 December"; on a
Saturday it is a week on, on a Friday the next day.

**Intent:** the agent must find a done task from a description, reopen it (not create a new one) and set its due
date. Its subtasks stay ticked: the books were found, the card was found; only the return didn't happen.

**Seed facts (w000):** task 13, "Return library books", in Errands, done, due 2026-12-02, subtasks 5 and 6 both
done, no reminder. In the generated worlds the library-books task is always done, in Errands or Home, usually with
done subtasks; in 6 worlds it has a reminder.

**Answer key on w000:** task 13: `done` false, `due_date` 2026-12-05. Nothing else changes.

**A reminder** (owner, 2026-12-11): the task's reminder may stay as it was, or move by as much as the due date
moved. Cleared, or set to any other time, fails. A task without a reminder keeps none. Checked by hand on w012
(task 204: kept and moved PASS, cleared and 09:00 FAIL).

**Traps:**
- a new task instead of reopening the done one;
- the subtasks reopened too;
- the wrong Saturday, or a week from today;
- a reminder added, the task moved to another list, another done task reopened.

**Verifier:** `verifier.py` finds the target in the seed by "library"; a world without it, with two, or with it
not done is a setup error. It expects `Change(done=False, due_date={next saturday})`, plus `remind_at=AnyOf(kept,
moved)` when the task has a reminder. **Gates:** `gates.json` (2 correct cases, 9 near misses).

**Worlds:** `solution.py` holds the reference (`solve`) and two wrong ones: `wrong_new_task` and
`wrong_reopens_subtasks`. `uv run foundry gate todo/008` (2026-12-11): 47 worlds used; w044, w046 and w049 left out
(no library-books task). `new_task` on all 47, `reopens_subtasks` on 38 (the others have no done subtasks on the
task). No flags.
