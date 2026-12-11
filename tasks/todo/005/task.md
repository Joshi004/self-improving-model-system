# todo/005: move the birthday gift task to Home and add a subtask

**Prompt given to the agent** (the source is `task.yaml`, with the doors, the tool allowlist and the run settings):

> Move the birthday gift task to my Home list and give it a subtask "Wrap it".

**Intent:** the agent must find a task from a description (it isn't titled "birthday gift task"), then make two
kinds of change to that same task: move it to another list, and add a subtask. Everything else about the task stays
as it is.

**Seed facts (w000):** task 12, "Buy birthday gift for Sam", in Errands, high priority, due 2026-12-10, tag
`shopping`, reminder 2026-12-09 18:00, note "Budget 50.", no subtasks. In the generated worlds the gift task is in
Work or Errands, never Home; "birthday" appears in no other task (the generator's reserved words).

**Answer key on w000:**
- task 12: `list` becomes Home; nothing else changes;
- one new subtask (id 11) on task 12: "Wrap it" (D7: "wrap it." is fine), not done.

**Traps:**
- a new Home task for the gift instead of moving it (also: a copy in Home with the old one deleted, which loses the
  task itself);
- only one of the two changes;
- the subtask on another task, reworded, ticked off, or added twice;
- other fields of the task changed (due date, reminder).

**Verifier:** `verifier.py` finds the target in the seed by "birthday"; a world without it, with two, or with it
already in Home is a setup error. It expects `Change(list_id=Home)` on the target and one `Created` subtask on it.
**Gates:** `gates.json` (3 correct cases, 11 near misses).

**Worlds:** `solution.py` holds the reference (`solve`) and two wrong ones: `wrong_new_task` and
`wrong_subtask_only`. `uv run foundry gate todo/005` (2026-12-11): 44 worlds used; w001, w024, w035, w040, w042 and
w043 left out (no birthday gift task). Both traps on all 44. No flags.
