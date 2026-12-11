"""Verifier for todo/002: 'Add "Call the plumber" to my Home list, due {+8d}, high priority,
tagged phone, with a reminder at 9am that day.'

Not signed off yet (docs/02: the owner owns the verifiers).

What this file decides (the task's own logic):
  - one new task, recognised by every field the prompt names:
      list        Home
      title       "Call the plumber", compared as D7 says: case, spaces and a final full stop aside
      due_date    {+8d}: 8 days after the world's today, the date the model read in the prompt
      priority    high
      tags        exactly [phone]
      remind_at   09:00 on the due day
      done        false
    Notes are free: the prompt says nothing about them.
  - a setup error if the world already has a plumber task ("plumber" is reserved to this task in
    the generator's word lists, so it shouldn't happen).

What the shared check (world.check, src/sims/verify) adds for every task:
  - a second plumber task fails ("unexpected: tasks N ... was created");
  - any other change fails: another task edited, completed, deleted, ...
"""

from __future__ import annotations

from datetime import datetime, time

from sims.verify import Created, Text, Verdict, World
from sims.verify.dates import resolve


def verify(world: World) -> Verdict:
    home = next(row["id"] for row in world.seed("lists").values() if row["name"] == "Home")
    due = resolve("{+8d}", world.today)
    remind = datetime.combine(due, time(9, 0))

    reasons = [
        f"setup error: the seed already has a plumber task ({tid})"
        for tid, t in world.seed("tasks").items()
        if "plumber" in t["title"].lower()
    ]
    return world.check(
        [
            Created(
                "tasks",
                list_id=home,
                title=Text("Call the plumber"),
                due_date=due,
                priority="high",
                tags=["phone"],
                remind_at=remind,
                done=False,
            )
        ],
        reasons=reasons,
        details={"due": due, "remind_at": remind},
    )
