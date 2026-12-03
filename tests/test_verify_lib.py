"""The shared side-effect rules (src/sims/verify), on plain data: no database, no Docker.

Every task's verifier goes through these rules, so proving them here proves them for all.
"""

from __future__ import annotations

import copy
from datetime import date

import pytest

from sims.verify import Change, Created, Deleted, diff_world, evaluate

SEED = {
    "lists": {1: {"id": 1, "name": "Work"}, 2: {"id": 2, "name": "Home"}},
    "tasks": {
        5: {
            "id": 5,
            "list_id": 2,
            "title": "Pay bill",
            "due_date": date(2026, 11, 28),
            "done": False,
            "updated_at": "t0",
        },
        6: {
            "id": 6,
            "list_id": 2,
            "title": "Fix tap",
            "due_date": date(2026, 12, 1),
            "done": False,
            "updated_at": "t0",
        },
        9: {
            "id": 9,
            "list_id": 2,
            "title": "Chimney",
            "due_date": date(2026, 12, 15),
            "done": False,
            "updated_at": "t0",
        },
    },
    "activity": {},
}
SKIP = {"skip_tables": ["activity"], "skip_columns": ["tasks.updated_at"]}
GOAL = [Change("tasks", 5, done=True), Change("tasks", 6, done=True)]


def world(**edits):
    """A copy of the seed with edits applied: edits = {"tasks": {5: {"done": True}}}."""
    now = copy.deepcopy(SEED)
    for table, rows in edits.items():
        for key, values in rows.items():
            if values is None:
                del now[table][key]
            else:
                now[table].setdefault(key, {}).update(values)
    return now


def run(now, expected=GOAL, touched=()):
    return evaluate(SEED, now, expected, touched=touched, **SKIP)


def failed(ev):
    return bool(ev.missing or ev.unexpected or ev.setup)


# --- the goal ------------------------------------------------------------------------------


def test_passes_when_exactly_the_expected_changes_happen():
    ev = run(world(tasks={5: {"done": True, "updated_at": "t1"}, 6: {"done": True}}))
    assert not failed(ev), ev
    assert not ev.warnings


def test_start_state_fails_with_every_change_missing():
    ev = run(world())
    assert ev.missing == [
        "missing: tasks 5 ('Pay bill'): done should be true, is false",
        "missing: tasks 6 ('Fix tap'): done should be true, is false",
    ]


def test_expected_row_deleted_is_missing_not_silently_ok():
    ev = run(world(tasks={5: None, 6: {"done": True}}))
    assert ev.missing == [
        "missing: tasks 5 ('Pay bill') should end with done=true, but it was deleted"
    ]


# --- side effects: caught everywhere, whatever the task mentions ---------------------------


@pytest.mark.parametrize(
    "edits, reason",
    [
        (
            {"tasks": {9: {"done": True}}},
            "unexpected: tasks 9 ('Chimney'): done changed false -> true",
        ),
        (
            {"tasks": {9: {"due_date": date(2026, 12, 31)}}},
            "unexpected: tasks 9 ('Chimney'): due_date changed 2026-12-15 -> 2026-12-31",
        ),
        # a table the task never names
        (
            {"lists": {2: {"name": "House"}}},
            "unexpected: lists 2 ('Home'): name changed 'Home' -> 'House'",
        ),
        # a column nobody listed anywhere: no fixed column list to forget
        (
            {"tasks": {9: {"brand_new_column": 1}}},
            "unexpected: tasks 9 ('Chimney'): brand_new_column changed null -> 1",
        ),
        ({"tasks": {9: None}}, "unexpected: tasks 9 ('Chimney') was deleted"),
        (
            {"tasks": {20: {"id": 20, "title": "Extra"}}},
            "unexpected: tasks 20 ('Extra') was created",
        ),
        # the right row, but one more column than asked
        (
            {"tasks": {5: {"list_id": 1}}},
            "unexpected: tasks 5 ('Pay bill'): list_id changed 2 -> 1",
        ),
    ],
)
def test_any_other_change_fails(edits, reason):
    now = world(tasks={5: {"done": True}, 6: {"done": True}})
    for table, rows in edits.items():
        for key, values in rows.items():
            if values is None:
                del now[table][key]
            else:
                now[table].setdefault(key, {}).update(values)
    ev = run(now)
    assert reason in ev.unexpected, ev.unexpected


def test_skipped_tables_and_columns_are_not_compared():
    now = world(tasks={5: {"done": True, "updated_at": "t9"}, 6: {"done": True}})
    now["activity"][1] = {"id": 1, "task_id": 5}
    assert not failed(run(now))


# --- warnings: changed and changed back ---------------------------------------------------


def test_touched_but_unchanged_row_is_a_warning_not_a_failure():
    now = world(tasks={5: {"done": True}, 6: {"done": True}})
    ev = run(now, touched=[("tasks", 5), ("tasks", 6), ("tasks", 9)])
    assert not failed(ev)
    assert ev.warnings == ["tasks 9 ('Chimney') was changed and changed back: it ends as seeded"]


def test_touched_and_changed_row_is_a_failure_not_a_warning():
    now = world(tasks={5: {"done": True}, 6: {"done": True}, 9: {"done": True}})
    ev = run(now, touched=[("tasks", 9)])
    assert ev.unexpected and not ev.warnings


# --- Created and Deleted ------------------------------------------------------------------


def test_created_matches_a_new_row_by_its_values():
    now = world(tasks={20: {"id": 20, "title": "Buy milk", "list_id": 2, "done": False}})
    assert not failed(run(now, [Created("tasks", title="Buy milk", list_id=2)]))
    ev = run(now, [Created("tasks", title="Buy milk", list_id=1)])
    assert ev.missing == ["missing: no new tasks row with title='Buy milk', list_id=1"]
    assert ev.unexpected == ["unexpected: tasks 20 ('Buy milk') was created"]


def test_deleted():
    assert not failed(run(world(tasks={9: None}), [Deleted("tasks", 9)]))
    ev = run(world(), [Deleted("tasks", 9)])
    assert ev.missing == ["missing: tasks 9 ('Chimney') should be deleted, but it still exists"]


# --- mistakes in the task itself ----------------------------------------------------------


@pytest.mark.parametrize(
    "expected, error",
    [
        ([Change("tasks", 9, done=False)], "is already true in the seed"),
        ([Change("tasks", 99, done=True)], "no such row in the seed"),
        ([Change("tasks", 5, updated_at="t1")], "names what is not compared"),
        ([Change("activity", 1, task_id=5)], "names what is not compared"),
        ([Deleted("tasks", 99)], "no such row in the seed"),
    ],
)
def test_setup_errors(expected, error):
    ev = run(world(), expected)
    assert ev.setup and error in ev.setup[0], ev.setup


def test_unknown_expectation_type_is_refused():
    with pytest.raises(TypeError):
        run(world(), [("tasks", 5, "done")])


def test_diff_lists_each_row_once_in_order():
    now = world(tasks={9: {"done": True}, 5: {"done": True}}, lists={1: {"name": "Job"}})
    assert [(d.table, d.key, d.kind) for d in diff_world(SEED, now, **SKIP)] == [
        ("lists", 1, "changed"),
        ("tasks", 5, "changed"),
        ("tasks", 9, "changed"),
    ]
