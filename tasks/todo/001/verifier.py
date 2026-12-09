"""Verifier for todo/001: "Mark every overdue task in my Home list as done."

Signed off by the owner on 2026-12-09 (docs/02: the owner owns the verifiers).

What this file decides (the task's own logic):
  - the targets: Home tasks that were open and overdue in the SEED (not done, due_date < today).
    Strictly before today: a task due today is not overdue.
  - the expected change for each target: done becomes true. Nothing else is expected.

What the shared check (world.check, src/sims/verify) adds for every task:
  - every table and column is compared with the seed (minus envs/todo/verify.toml's skips:
    the activity log, updated_at, completed_at);
  - FAIL "missing" if a target is not done;
  - FAIL "unexpected" for any other change: another task completed, edited, created, deleted
    or reopened, a list renamed, an extra field changed on a target, ...
  - warnings (no failure) for tasks written to but ending as seeded.

Only the end state counts: how the agent got there does not. Task 7 (overdue, already done)
may be completed again: that changes nothing, so it is neither expected nor a side effect.
"""

from __future__ import annotations

from sims.verify import Change, Verdict, World


def verify(world: World) -> Verdict:
    seed = world.seed("tasks")
    home = next(row["id"] for row in world.seed("lists").values() if row["name"] == "Home")

    # The tasks the instruction is about, decided from the seed, not from the final state.
    targets = sorted(
        tid
        for tid, t in seed.items()
        if t["list_id"] == home
        and not t["done"]
        and t["due_date"] is not None
        and t["due_date"] < world.today
    )
    reasons = [] if targets else ["setup error: the seed has no overdue open Home task"]

    return world.check(
        [Change("tasks", tid, done=True) for tid in targets],
        reasons=reasons,
        details={
            "targets": targets,
            "done_now": sorted(tid for tid, t in world.now("tasks").items() if t["done"]),
        },
    )
