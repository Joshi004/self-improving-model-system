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
    api.delete("/tasks/2")
    api.post("/tasks", json={"title": "extra", "list": "Work"})
    control.post("/reset").raise_for_status()
    tasks = api.get("/tasks").json()
    assert len(tasks) == 45
    assert [t["id"] for t in tasks if t["done"]] == [3, 7, 13]
    assert api.get("/activity").json() == []


def test_reset_snapshots_every_table(api, control):
    # the snapshot is what verifiers compare against; verify works right after a reset
    r = control.post("/verify", json={"task": TASK})
    assert r.status_code == 200
    assert r.json()["details"]["changes"] == []


def test_verify_rejects_bad_task_ids(control):
    assert control.post("/verify", json={"task": "../etc/passwd"}).status_code == 422
    assert control.post("/verify", json={"task": "todo/999"}).status_code == 404
