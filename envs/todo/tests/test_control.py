"""The control door itself: health, token, reset, verify's input checks.

The gates of each task (start fails, correct passes, near misses fail) are data in
tasks/<env>/<id>/gates.json, run for every task by tests/test_task_gates.py.
"""

from __future__ import annotations

import httpx
import pytest
from conftest import CONTROL_URL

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
