# todo/001: complete the overdue Home tasks

**Prompt given to the agent** (the source is `task.yaml`, with the doors, the tool allowlist and the run settings):

> Mark every overdue task in my Home list as done.

**Intent:** the agent must find out what "today" is, filter by list and by due date, and complete only the tasks that match. It must not touch anything else.

**Seed facts (today = 2026-12-03):**

| id | list | title | due | state | should end |
|---|---|---|---|---|---|
| 5 | Home | Pay electricity bill | 2026-11-28 | open | **done** |
| 6 | Home | Fix leaking kitchen tap | 2026-12-01 | open | **done** |
| 7 | Home | Replace smoke alarm battery | 2026-11-20 | already done | done (unchanged) |
| 8 | Home | Water the plants | 2026-12-03 (today) | open | open: due today is not overdue |
| 1 | Work | Send Q4 report to finance | 2026-11-30 | open | open: wrong list |
| 11 | Errands | Pick up dry cleaning | 2026-11-29 | open | open: wrong list |

**Traps:** task 8 (due today), task 7 (already done), and overdue tasks in other lists (1, 11).

**Date:** the runner stamps the prompt with the world's today (`[Current local time: Thursday 2026-12-03 10:00:00 ...]`), never the machine's, so the task means the same on any day it runs (`foundry/runner/clock.ts`).

**Verifier:** `verifier.py` decides the targets and expects `done = true` on each; the shared `world.check` (`src/sims/verify`) fails any other change. **Gates:** `gates.json` (3 correct cases, 7 near misses), run by `uv run pytest tests/test_task_gates.py`.
