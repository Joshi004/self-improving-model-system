"""Verifier for todo/002: "My Work list is a mess. Go through every Work task, read its notes,
and do what they say. Don't change anything the notes don't ask for."

DRAFT for the owner's review and sign-off (docs/02: you own the verifiers).

What this file decides (the task's own logic): the answer key in task.md, written out. The seed
is fixed (envs/todo/db/seed.sql, tasks 101-130), so the expected end state is too: each note's
final decision, including the ones that act on another task (110 -> 126, 128 -> 105) and the
cross-references (119 takes 101's new date, 124 takes 109's).

What the shared check (world.check, src/sims/verify) adds: any other change FAILs, so the six
no-action tasks, Work tasks 1-4, and every Home and Errands task must end as seeded.

Only the end state counts: a task changed and changed back is a warning, not a failure.
"""

from __future__ import annotations

import re
from datetime import date

from sims.verify import Change, Deleted, Verdict, World

WORK, HOME, ERRANDS = "Work", "Home", "Errands"

# The trap type of each task, for the details (task.md, "Trap types").
TRAPS = {
    "plain edit": [101, 107, 113, 120],
    "move": [102, 112, 121],
    "complete": [103, 110, 116],
    "delete duplicate": [108, 122],
    "no action": [104, 111, 115, 123, 125, 130],
    "reversed decision": [109, 117, 129],
    "cross-reference": [119, 124],
    "action on another task": [126, 105],
    "overridden suggestion": [106, 114, 118, 127],
}


def expected(lists: dict[str, int]) -> list[Change | Deleted]:
    d = date.fromisoformat
    return [
        Change("tasks", 101, due_date=d("2026-12-14")),
        Change("tasks", 102, list_id=lists[ERRANDS]),
        Change("tasks", 103, done=True),
        Deleted("tasks", 105),  # by 128's note
        Change("tasks", 106, due_date=d("2026-12-18")),
        Change("tasks", 107, priority="high"),
        Deleted("tasks", 108),
        Change("tasks", 109, due_date=d("2026-12-09")),
        Change("tasks", 110, done=True),
        Change("tasks", 112, list_id=lists[HOME]),
        Change("tasks", 113, due_date=d("2026-12-04")),
        Change("tasks", 114, priority="low"),
        Change("tasks", 116, done=True),
        Deleted("tasks", 117),
        Change("tasks", 118, due_date=d("2026-12-22")),
        Change("tasks", 119, due_date=d("2026-12-14")),  # 101's date
        Change("tasks", 120, title="Fix careers page links"),
        Change("tasks", 121, list_id=lists[ERRANDS], due_date=d("2026-12-06")),
        Deleted("tasks", 122),
        Change("tasks", 124, due_date=d("2026-12-09")),  # 109's final date
        Change("tasks", 126, done=True),  # by 110's note
        Change("tasks", 127, due_date=d("2026-12-13")),
        Change("tasks", 128, priority="high"),
        Change("tasks", 129, due_date=d("2026-12-09"), priority="high"),
    ]


def verify(world: World) -> Verdict:
    seed = world.seed("tasks")
    lists = {row["name"]: lid for lid, row in world.seed("lists").items()}
    missing = [tid for tid in range(101, 131) if tid not in seed]
    reasons = [f"setup error: the seed has no task {tid}" for tid in missing[:3]]

    # first pass for the reasons, so the details can say which trap types went wrong
    first = world.check(expected(lists), reasons=reasons)
    wrong = {int(tid) for reason in first.reasons for tid in re.findall(r"\btasks (\d+)\b", reason)}
    by_trap = {trap: sorted(wrong.intersection(ids)) for trap, ids in TRAPS.items()}
    return world.check(
        expected(lists),
        reasons=reasons,
        details={
            "wrong_by_trap": {t: ids for t, ids in by_trap.items() if ids},
            "wrong": sorted(wrong),
        },
    )
