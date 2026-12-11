# todo/002: add a task with every field right

**Prompt given to the agent** (the source is `task.yaml`, with the doors, the tool allowlist and the run settings):

> Add "Call the plumber" to my Home list, due {+8d}, high priority, tagged phone, with a reminder at 9am that day.

`{+8d}` is a date slot: after reset, Foundry fills it from the world's today (`src/sims/verify/dates.py`). On w000
(Thursday 2026-12-03) the model reads "due Friday 11 December". Near New Year the year is added ("Friday 8 January
2027").

**Intent:** the agent must turn one sentence into one task, with each field the sentence names, and change
nothing else. It must work out the date (the prompt gives it, the stamp gives the year) and put the reminder on the
due day, not today.

**Answer key on w000:** one new task (id 19):

| field | value |
|---|---|
| list | Home |
| title | Call the plumber (D7: "call the plumber." is fine; "Call plumber" or `"Call the plumber"` with quotes is not) |
| due_date | 2026-12-11 |
| priority | high |
| tags | exactly `[phone]` |
| remind_at | 2026-12-11 09:00 |
| done | false |
| notes | anything: the prompt says nothing about them |

**Traps:** the wrong list, the reminder at 9am today, another spelling of the tag or an extra tag, the task
created twice, an existing task (6, the kitchen tap) edited instead of a new one.

**Verifier:** `verifier.py` expects one `Created(...)` row with all the fields above; the shared `world.check`
(`src/sims/verify`) fails any other change, a second plumber task included. **Gates:** `gates.json` (4 correct
cases, 13 near misses), run by `uv run pytest tests/test_task_gates.py`.

**Worlds:** `solution.py` holds the reference (`solve`) and four wrong ones: `wrong_list`, `wrong_reminder_today`,
`wrong_tag`, `wrong_twice`. `uv run foundry gate todo/002` (2026-12-11): all 50 worlds used, each with all four
traps (none depends on the world). No flags.
