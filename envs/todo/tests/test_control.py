"""The control door itself: health, token, reset, verify's input checks.

The gates of each task (start fails, correct passes, near misses fail) are data in
tasks/<env>/<id>/gates.json, run for every task by tests/test_task_gates.py.
"""

from __future__ import annotations

import httpx
import pytest
from conftest import CONTROL_URL, WORLDS

TASK = "todo/001"


# --- the door itself ------------------------------------------------------------------


def test_health_is_open_and_green():
    assert httpx.get(f"{CONTROL_URL}/health", timeout=10).json() == {
        "db": "ok",
        "backend": "ok",
        "mcp": "ok",
    }


@pytest.mark.parametrize("path", ["/reset", "/verify"])
@pytest.mark.parametrize("auth", [None, "Bearer wrong"])
def test_reset_and_verify_need_the_token(path, auth):
    headers = {"Authorization": auth} if auth else {}
    r = httpx.post(f"{CONTROL_URL}{path}", json={"task": TASK}, headers=headers, timeout=10)
    assert r.status_code == 401


def test_reset_restores_the_seed(api, control):
    api.post("/tasks/1/complete")
    api.delete("/tasks/2")  # and its subtasks
    api.post("/tasks", json={"title": "extra", "list": "Work"})
    api.post("/tasks/4/subtasks", json={"title": "extra"})
    api.post("/tasks/1/tags/add", json={"tags": ["extra"]})
    control.post("/reset").raise_for_status()
    tasks = api.get("/tasks").json()
    assert len(tasks) == 18
    assert [t["id"] for t in tasks if t["done"]] == [3, 7, 13, 17]
    assert sum(len(t["subtasks"]) for t in tasks) == 10
    assert api.get("/tasks/1").json()["tags"] == ["finance", "urgent"]
    assert api.get("/meta/today").json()["world"] == "w000"
    assert api.get("/activity").json() == []


def test_reset_without_a_world_loads_w000_and_names_it(control):
    r = control.post("/reset")
    assert r.status_code == 200
    assert r.json() == {"status": "reset", "world": "w000", "now": "2026-12-03T10:00:00"}


def test_reset_loads_the_world_it_is_given(api, control):
    reply = control.post("/reset", json={"world": "w001"}).json()
    clock = api.get("/meta/today").json()
    assert clock["world"] == reply["world"] == "w001"
    assert clock["now"] == reply["now"]
    # and back: a reset without a world is w000 again
    control.post("/reset").raise_for_status()
    assert api.get("/meta/today").json()["world"] == "w000"


@pytest.mark.parametrize("world", ["w1", "w0001", "W001", "../w000", "seed", ""])
def test_reset_refuses_a_bad_world_name(control, world):
    assert control.post("/reset", json={"world": world}).status_code == 422


def test_reset_refuses_an_unknown_world(control):
    r = control.post("/reset", json={"world": "w999"})
    assert r.status_code == 404
    assert "w999" in r.json()["detail"]


@pytest.mark.parametrize("world", WORLDS)
def test_every_world_loads_and_takes_new_rows(api, control, world):
    """A world that forgets to move its id sequences (setval) fails here, on the first new row."""
    reply = control.post("/reset", json={"world": world})
    assert reply.status_code == 200, reply.text
    assert reply.json()["world"] == world
    assert api.get("/meta/today").json()["world"] == world
    ids = [t["id"] for t in api.get("/tasks").json()]
    task = api.post("/tasks", json={"title": "A new task", "list": "Home"})
    assert task.status_code == 201, task.text
    assert task.json()["id"] > max(ids, default=0)
    subtask = api.post(f"/tasks/{task.json()['id']}/subtasks", json={"title": "A new step"})
    assert subtask.status_code == 201, subtask.text
    verdict = control.post("/verify", json={"task": TASK}).json()
    assert verdict["details"]["today"] == reply.json()["now"][:10]
    assert verdict["details"]["clock"] == reply.json()["now"]


def test_the_verifier_gets_the_loaded_worlds_clock(api, control):
    """On a generated world (worlds/generate.py), todo/001's targets follow that world's today,
    not w000's: the expectation comes from the world's own rows, so a regenerated w001 keeps it."""
    reply = control.post("/reset", json={"world": "w001"}).json()
    today = reply["now"][:10]
    assert today != "2026-12-03"
    details = control.post("/verify", json={"task": TASK}).json()["details"]
    assert details["today"] == today
    assert details["clock"] == reply["now"]
    home = api.get("/tasks", params={"list": "Home"}).json()
    overdue_open = sorted(
        t["id"] for t in home if not t["done"] and t["due_date"] and t["due_date"] < today
    )
    assert overdue_open, "w001 should have an open overdue Home task"
    assert details["targets"] == overdue_open


def test_reset_snapshots_every_table(api, control):
    # the snapshot is what verifiers compare against; verify works right after a reset
    r = control.post("/verify", json={"task": TASK})
    assert r.status_code == 200
    assert r.json()["details"]["changes"] == []


def test_verify_rejects_bad_task_ids(control):
    assert control.post("/verify", json={"task": "../etc/passwd"}).status_code == 422
    assert control.post("/verify", json={"task": "todo/999"}).status_code == 404


# --- what verify sees: subtasks, cascades, the activity log -------------------------------


def test_a_subtask_change_is_reported_as_a_subtask_not_its_task(api, control):
    api.post("/tasks/5/complete")
    api.post("/tasks/6/complete")
    api.post("/subtasks/3/complete")
    verdict = control.post("/verify", json={"task": TASK}).json()
    assert verdict["reasons"] == [
        "unexpected: subtasks 3 ('Rehearse once'): done changed false -> true"
    ]


def test_a_subtask_changed_and_changed_back_is_a_warning(api, control):
    api.post("/tasks/5/complete")
    api.post("/tasks/6/complete")
    api.post("/subtasks/3/complete")
    api.post("/subtasks/3/reopen")
    verdict = control.post("/verify", json={"task": TASK}).json()
    assert verdict["passed"], verdict["reasons"]
    assert verdict["warnings"] == [
        "subtasks 3 ('Rehearse once') was changed and changed back: it ends as seeded"
    ]


def test_subtasks_deleted_with_their_task_are_named_with_it(api, control):
    # control reads the cascade from the schema (the library's own rules: tests/test_verify_lib.py)
    api.post("/tasks/5/complete")
    api.post("/tasks/6/complete")
    api.delete("/tasks/13")
    verdict = control.post("/verify", json={"task": TASK}).json()
    assert verdict["reasons"] == [
        "unexpected: tasks 13 ('Return library books') was deleted, and with it subtasks 5, 6"
    ]


def test_tag_and_reminder_changes_are_task_changes(api, control):
    api.post("/tasks/5/complete")
    api.post("/tasks/6/complete")
    api.post("/tasks/9/tags/remove", json={"tags": ["phone"]})
    api.patch("/tasks/12", json={"remind_at": None})
    verdict = control.post("/verify", json={"task": TASK}).json()
    assert verdict["reasons"] == [
        "unexpected: tasks 9 ('Book chimney cleaning'): tags changed ['phone', 'repair'] -> ['repair']",
        "unexpected: tasks 12 ('Buy birthday gift for Sam'): remind_at changed 2026-12-09 18:00 -> null",
    ]
