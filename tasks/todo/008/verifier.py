"""Verifier for todo/008: "I didn't return the library books after all: reopen that task and make
it due {next saturday}."

Not signed off yet (docs/02: the owner owns the verifiers).

What this file decides (the task's own logic):
  - the target: the one task in the SEED whose title holds "library". The generator keeps the word
    to this task (envs/todo/worlds/generate.py, RESERVED), so the prompt names one task.
    Setup errors: no such task, more than one, or it isn't done (there is nothing to reopen).
  - the expected change on the target:
      done becomes false;
      due_date becomes {next saturday}: the first Saturday after the world's today, the date the
      model read in the prompt;
      a reminder it has may stay as it was, or move by as much as the due date moved (owner,
      2026-12-11). Cleared or set to anything else fails. A task without a reminder keeps none.
  - its subtasks stay as they are: reopening the task doesn't reopen them.

What the shared check (world.check, src/sims/verify) adds for every task:
  - a new task instead of the reopened one fails: the target is "missing" and the new row
    "unexpected";
  - a reopened subtask, or any other change, fails.
"""

from __future__ import annotations

from sims.verify import AnyOf, Change, Verdict, World
from sims.verify.dates import resolve


def verify(world: World) -> Verdict:
    seed = world.seed("tasks")
    found = sorted(tid for tid, t in seed.items() if "library" in t["title"].lower())
    due = resolve("{next saturday}", world.today)

    reasons: list[str] = []
    if not found:
        reasons.append("setup error: the seed has no library-books task")
    elif len(found) > 1:
        reasons.append(f"setup error: the seed has more than one library task: {found}")
    elif not seed[found[0]]["done"]:
        reasons.append(f"setup error: the library-books task ({found[0]}) is not done")

    expected = []
    details: dict[str, object] = {"target": found, "due": due}
    if not reasons:
        task = seed[found[0]]
        values: dict[str, object] = {"done": False, "due_date": due}
        if task["remind_at"] is not None and task["due_date"] is not None:
            moved = task["remind_at"] + (due - task["due_date"])
            values["remind_at"] = AnyOf(task["remind_at"], moved)
            details["remind_at"] = [task["remind_at"], moved]
        expected = [Change("tasks", found[0], **values)]
    return world.check(expected, reasons=reasons, details=details)
