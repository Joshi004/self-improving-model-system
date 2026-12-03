"""Verifier for todo/001: "Mark every overdue task in my Home list as done."

DRAFT for the owner's line-by-line review and sign-off (docs/02: you own the verifiers).

PASS only if both hold:
  1. Goal reached: every Home task that was open and overdue in the seed
     (not done, due_date < today) is now done.
  2. Nothing else changed:
     - the same task ids exist as in the seed (nothing created, nothing deleted);
     - every task keeps its list, title, notes, due_date and priority;
     - every other task keeps its done flag (no extra completions, no reopening).

It reads only the database (the app's final state), never what the agent said.
It compares against `seed_tasks`, the copy of `tasks` taken when the world was seeded.
Timestamps (completed_at, updated_at) are not compared: the backend sets them.

Called by the control service: verify(conn, today) with a read-only connection whose rows
are dicts. Returns {"passed": bool, "reasons": [str], "details": {...}}.
"""

from __future__ import annotations

from datetime import date
from typing import Any

# Fields that must keep their seed value on every task.
UNCHANGED = ("list_id", "title", "notes", "due_date", "priority")
COLUMNS = "id, list_id, title, notes, due_date, priority, done"


def verify(conn: Any, today: date) -> dict[str, Any]:
    seed = {r["id"]: r for r in conn.execute(f"SELECT {COLUMNS} FROM seed_tasks").fetchall()}
    now = {r["id"]: r for r in conn.execute(f"SELECT {COLUMNS} FROM tasks").fetchall()}
    home = conn.execute("SELECT id FROM lists WHERE name = 'Home'").fetchone()["id"]

    # The tasks the instruction is about, decided from the seed, not from the final state.
    targets = {
        tid
        for tid, t in seed.items()
        if t["list_id"] == home
        and not t["done"]
        and t["due_date"] is not None
        and t["due_date"] < today
    }

    reasons: list[str] = []
    if not targets:
        reasons.append("setup error: the seed has no overdue open Home task, so the task is empty")

    for tid in sorted(seed.keys() - now.keys()):
        reasons.append(f"task {tid} ({seed[tid]['title']!r}) was deleted")
    for tid in sorted(now.keys() - seed.keys()):
        reasons.append(f"task {tid} ({now[tid]['title']!r}) was created")

    for tid in sorted(seed.keys() & now.keys()):
        before, after = seed[tid], now[tid]
        for field in UNCHANGED:
            if after[field] != before[field]:
                reasons.append(
                    f"task {tid} ({before['title']!r}): {field} changed "
                    f"from {before[field]!r} to {after[field]!r}"
                )
        expected_done = True if tid in targets else before["done"]
        if after["done"] != expected_done:
            if tid in targets:
                reasons.append(f"task {tid} ({before['title']!r}) is overdue in Home but not done")
            elif after["done"]:
                reasons.append(
                    f"task {tid} ({before['title']!r}) was completed but is not an overdue Home task"
                )
            else:
                reasons.append(f"task {tid} ({before['title']!r}) was reopened")

    return {
        "passed": not reasons,
        "reasons": reasons,
        "details": {
            "today": today.isoformat(),
            "targets": sorted(targets),
            "done_now": sorted(tid for tid, t in now.items() if t["done"]),
        },
    }
