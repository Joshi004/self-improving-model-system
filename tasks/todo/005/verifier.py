"""Verifier for todo/005: 'Move the birthday gift task to my Home list and give it a subtask
"Wrap it".'

Not signed off yet (docs/02: the owner owns the verifiers).

What this file decides (the task's own logic):
  - the target: the one task in the SEED whose title holds "birthday". The generator keeps the word
    to this task (envs/todo/worlds/generate.py, RESERVED), so the prompt names one task.
    Setup errors: no such task (the world lacks it), more than one, or it is already in Home.
  - the expected changes:
      the target's list becomes Home, and nothing else about it changes (its due date, notes, tags
      and reminder stay as they are);
      one new subtask on the target, titled "Wrap it" (D7: case, spaces and a final full stop
      aside), not done.

What the shared check (world.check, src/sims/verify) adds for every task:
  - a new task instead of the moved one fails: the target is "missing" and the new row "unexpected";
  - the subtask on another task fails ("missing: no new subtasks row", and the other one unexpected);
  - any other change fails.
"""

from __future__ import annotations

from sims.verify import Change, Created, Text, Verdict, World


def verify(world: World) -> Verdict:
    home = next(row["id"] for row in world.seed("lists").values() if row["name"] == "Home")
    seed = world.seed("tasks")
    gifts = sorted(tid for tid, t in seed.items() if "birthday" in t["title"].lower())

    reasons: list[str] = []
    if not gifts:
        reasons.append("setup error: the seed has no birthday gift task")
    elif len(gifts) > 1:
        reasons.append(f"setup error: the seed has more than one birthday task: {gifts}")
    elif seed[gifts[0]]["list_id"] == home:
        reasons.append(f"setup error: the birthday gift task ({gifts[0]}) is already in Home")

    expected = []
    if not reasons:
        gift = gifts[0]
        expected = [
            Change("tasks", gift, list_id=home),
            Created("subtasks", task_id=gift, title=Text("Wrap it"), done=False),
        ]
    return world.check(expected, reasons=reasons, details={"target": gifts})
