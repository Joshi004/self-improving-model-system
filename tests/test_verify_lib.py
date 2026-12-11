"""The shared side-effect rules (src/sims/verify), on plain data: no database, no Docker.

Every task's verifier goes through these rules, so proving them here proves them for all.
"""

from __future__ import annotations

import copy
from datetime import date, datetime

import pytest

from sims.verify import AnyOf, Change, Created, Deleted, Text, diff_world, evaluate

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


# --- matchers: Text (D7) and AnyOf --------------------------------------------------------


@pytest.mark.parametrize(
    "written, ok",
    [
        ("Call the plumber", True),
        ("call the plumber", True),
        ("CALL THE PLUMBER", True),
        ("Call the plumber.", True),
        ("Call the plumber .", True),
        ("  Call  the\tplumber ", True),
        ("Call plumber", False),
        ("Call the plumber!", False),
        ("Call the plumber..", False),
        ("Phone the plumber", False),
        ("Call the plumbers", False),
        (None, False),
    ],
)
def test_text_matches_after_normalising_d7(written, ok):
    assert Text("Call the plumber").matches(written) is ok


def test_text_with_its_own_full_stop_matches_without_one():
    note = Text("Ticket 4417. Two shirts and a coat.")
    assert note.matches("Ticket 4417. Two shirts and a coat")
    assert not note.matches("Ticket 4471. Two shirts and a coat.")


def test_text_needs_text():
    for bad in ["", "  ", ".", None]:
        with pytest.raises(ValueError):
            Text(bad)


def test_created_with_text():
    row = {"id": 20, "title": "call the plumber.", "list_id": 2}
    expected = [Created("tasks", title=Text("Call the plumber"), list_id=2)]
    assert not failed(run(world(tasks={20: row}), expected))

    ev = run(world(tasks={20: dict(row, title="Call plumber")}), expected)
    assert ev.missing == [
        (
            "missing: no new tasks row with title='Call the plumber' "
            "(case, spaces and a final full stop aside), list_id=2"
        )
    ]


def test_created_with_text_still_catches_a_duplicate():
    a = {"id": 20, "title": "Call the plumber", "list_id": 2}
    b = {"id": 21, "title": "call the plumber", "list_id": 2}
    ev = run(world(tasks={20: a, 21: b}), [Created("tasks", title=Text("Call the plumber"))])
    assert not ev.missing
    assert ev.unexpected == ["unexpected: tasks 21 ('call the plumber') was created"]


def test_change_with_text():
    expected = [Change("tasks", 9, title=Text("Book the chimney sweep"))]
    assert not failed(run(world(tasks={9: {"title": "book the chimney sweep."}}), expected))
    ev = run(world(tasks={9: {"title": "Book chimney sweep"}}), expected)
    assert ev.missing == [
        (
            "missing: tasks 9 ('Chimney'): title should be 'Book the chimney sweep' "
            "(case, spaces and a final full stop aside), is 'Book chimney sweep'"
        )
    ]


def test_change_with_text_already_true_is_a_setup_error():
    ev = run(world(), [Change("tasks", 9, title=Text("chimney."))])
    assert ev.setup and "is already true in the seed" in ev.setup[0]


MOVED = [
    Change(
        "tasks",
        5,
        due_date=date(2026, 12, 5),
        remind_at=AnyOf(datetime(2026, 11, 28, 9), datetime(2026, 12, 5, 9)),
    )
]
REMINDER_SEED = {5: {"remind_at": datetime(2026, 11, 28, 9)}}


def run_moved(tasks):
    seed = world(tasks=REMINDER_SEED)
    now = copy.deepcopy(seed)
    for key, values in tasks.items():
        now["tasks"][key].update(values)
    return evaluate(seed, now, MOVED, **SKIP)


def test_any_of_kept_or_moved_both_pass():
    assert not failed(run_moved({5: {"due_date": date(2026, 12, 5)}}))
    assert not failed(
        run_moved({5: {"due_date": date(2026, 12, 5), "remind_at": datetime(2026, 12, 5, 9)}})
    )


def test_any_of_anything_else_is_missing():
    ev = run_moved({5: {"due_date": date(2026, 12, 5), "remind_at": None}})
    assert ev.missing == [
        (
            "missing: tasks 5 ('Pay bill'): remind_at should be one of 2026-11-28 09:00 or "
            "2026-12-05 09:00, is null"
        )
    ]
    assert not ev.unexpected


def test_any_of_does_not_hide_the_rest_of_the_change():
    ev = run_moved({})
    assert ev.missing == [
        "missing: tasks 5 ('Pay bill'): due_date should be 2026-12-05, is 2026-11-28"
    ]


def test_any_of_needs_a_value():
    with pytest.raises(ValueError):
        AnyOf()


def test_diff_lists_each_row_once_in_order():
    now = world(tasks={9: {"done": True}, 5: {"done": True}}, lists={1: {"name": "Job"}})
    assert [(d.table, d.key, d.kind) for d in diff_world(SEED, now, **SKIP)] == [
        ("lists", 1, "changed"),
        ("tasks", 5, "changed"),
        ("tasks", 9, "changed"),
    ]


# --- cascades: rows deleted with their parent -----------------------------------------------

CASCADE_SEED = {
    "tasks": {
        1: {"id": 1, "title": "Library books", "done": True},
        2: {"id": 2, "title": "Passport photos", "done": False},
    },
    "subtasks": {
        10: {"id": 10, "task_id": 1, "title": "Find the card", "done": True},
        11: {"id": 11, "task_id": 1, "title": "Pay the fee", "done": True},
        12: {"id": 12, "task_id": 2, "title": "Find a booth", "done": False},
    },
    "notes": {100: {"id": 100, "subtask_id": 10, "body": "in the drawer"}},
}
CASCADES = [("notes", "subtask_id", "subtasks"), ("subtasks", "task_id", "tasks")]


def cascade_world(**deleted):
    now = copy.deepcopy(CASCADE_SEED)
    for table, keys in deleted.items():
        for key in keys:
            del now[table][key]
    return now


def run_cascade(now, expected, cascades=CASCADES):
    return evaluate(CASCADE_SEED, now, expected, cascades=cascades)


def test_deleting_a_parent_covers_the_rows_deleted_with_it_at_any_depth():
    now = cascade_world(tasks=[1], subtasks=[10, 11], notes=[100])
    assert not failed(run_cascade(now, [Deleted("tasks", 1)]))


def test_without_the_cascade_the_child_rows_are_side_effects():
    now = cascade_world(tasks=[1], subtasks=[10, 11], notes=[100])
    ev = run_cascade(now, [Deleted("tasks", 1)], cascades=[])
    assert ev.unexpected == [
        "unexpected: notes 100 was deleted",
        "unexpected: subtasks 10 ('Find the card') was deleted",
        "unexpected: subtasks 11 ('Pay the fee') was deleted",
    ]


def test_an_unexpected_parent_deletion_names_its_children_in_one_reason():
    now = cascade_world(tasks=[1], subtasks=[10, 11], notes=[100])
    ev = run_cascade(now, [])
    assert ev.unexpected == [
        "unexpected: tasks 1 ('Library books') was deleted, and with it notes 100; subtasks 10, 11"
    ]


def test_a_child_deleted_on_its_own_is_unexpected():
    ev = run_cascade(cascade_world(subtasks=[12]), [Deleted("tasks", 1)])
    assert "unexpected: subtasks 12 ('Find a booth') was deleted" in ev.unexpected
    assert ev.missing == [
        "missing: tasks 1 ('Library books') should be deleted, but it still exists"
    ]


def test_deleting_one_parent_does_not_cover_another_parents_children():
    now = cascade_world(tasks=[1], subtasks=[10, 11, 12], notes=[100])
    ev = run_cascade(now, [Deleted("tasks", 1)])
    assert ev.unexpected == ["unexpected: subtasks 12 ('Find a booth') was deleted"]


def test_a_changed_child_is_reported_as_its_own_table():
    now = copy.deepcopy(CASCADE_SEED)
    now["subtasks"][12]["done"] = True
    ev = run_cascade(now, [])
    assert ev.unexpected == ["unexpected: subtasks 12 ('Find a booth'): done changed false -> true"]


# --- how values read in reasons ---------------------------------------------------------------


def test_lists_and_times_read_plainly():
    from datetime import datetime

    from sims.verify.diff import show

    assert show(["bills", "urgent"]) == "['bills', 'urgent']"
    assert show([]) == "[]"
    assert show(datetime(2026, 12, 4, 8, 0)) == "2026-12-04 08:00"
    assert show(datetime(2026, 12, 4, 8, 0, 30)) == "2026-12-04 08:00:30"
    assert show(date(2026, 12, 4)) == "2026-12-04"


# --- World.touched(): which rows the activity log says were written -------------------------


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _FakeConn:
    """Answers the two queries World makes before touched(): the table list and the log."""

    def __init__(self, log_rows):
        self.log_rows = log_rows
        self.sql: list[str] = []

    def execute(self, sql, params=None):
        self.sql.append(sql)
        if "pg_tables" in sql:
            return _Rows([{"tablename": "activity"}])
        return _Rows(self.log_rows)


def test_touched_reads_the_table_each_activity_row_names():
    from sims.verify import World

    conn = _FakeConn([{"t": "tasks", "k": 5}, {"t": "subtasks", "k": 12}])
    config = {
        "activity": {"table": "activity", "table_column": "row_table", "row_column": "row_id"}
    }
    world = World(conn, datetime(2026, 12, 3, 10, 0), config)
    assert world.touched() == [("tasks", 5), ("subtasks", 12)]
    assert '"row_table" AS t, "row_id" AS k' in conn.sql[-1]


def test_touched_with_one_fixed_table_still_works():
    from sims.verify import World

    conn = _FakeConn([{"k": 5}, {"k": 9}])
    config = {"activity": {"table": "activity", "row_table": "items", "row_column": "item_id"}}
    world = World(conn, datetime(2026, 12, 3, 10, 0), config)
    assert world.touched() == [("items", 5), ("items", 9)]


def test_the_world_clock_gives_today_and_the_time():
    from sims.verify import World

    world = World(_FakeConn([]), datetime(2027, 3, 15, 18, 30))
    assert world.today == date(2027, 3, 15)
    assert world.clock == datetime(2027, 3, 15, 18, 30)
