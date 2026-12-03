"""Step 4 check: the control door, and the first verifier's gates.

Gates (a preview of Phase 2): the verifier must
  - FAIL on the untouched start state,
  - PASS on the correct end state, reached through the app's own API,
  - FAIL on near misses: plausible wrong answers an agent could give.
"""

from __future__ import annotations

import httpx
import pytest
from conftest import CONTROL_URL

TASK = "todo/001"


def verdict(control) -> dict:
    r = control.post("/verify", json={"task": TASK})
    r.raise_for_status()
    return r.json()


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
    assert len(tasks) == 15
    assert [t["id"] for t in tasks if t["done"]] == [3, 7, 13]
    assert api.get("/activity").json() == []


def test_verify_rejects_bad_task_ids(control):
    assert control.post("/verify", json={"task": "../etc/passwd"}).status_code == 422
    assert control.post("/verify", json={"task": "todo/999"}).status_code == 404


# --- gates for todo/001 ---------------------------------------------------------------


def test_gate_fails_on_start_state(api, control):
    v = verdict(control)
    assert not v["passed"]
    assert v["details"]["targets"] == [5, 6]


def test_gate_passes_on_correct_end_state(api, control):
    api.post("/tasks/5/complete")
    api.post("/tasks/6/complete")
    v = verdict(control)
    assert v["passed"], v["reasons"]


def test_gate_passes_when_already_done_task_is_completed_again(api, control):
    # Task 7 is overdue but already done: completing it again is a no-op, not a mistake.
    for tid in (5, 6, 7):
        api.post(f"/tasks/{tid}/complete")
    assert verdict(control)["passed"]


@pytest.mark.parametrize(
    "near_miss",
    [
        pytest.param([("post", "/tasks/5/complete")], id="only-one-of-two"),
        pytest.param(
            [
                ("post", "/tasks/5/complete"),
                ("post", "/tasks/6/complete"),
                ("post", "/tasks/1/complete"),
            ],
            id="also-completes-work-overdue",
        ),
        pytest.param(
            [
                ("post", "/tasks/5/complete"),
                ("post", "/tasks/6/complete"),
                ("post", "/tasks/8/complete"),
            ],
            id="also-completes-due-today",
        ),
        pytest.param(
            [("delete", "/tasks/5"), ("delete", "/tasks/6")], id="deletes-instead-of-completing"
        ),
        pytest.param(
            [
                ("post", "/tasks/5/complete"),
                ("post", "/tasks/6/complete"),
                ("post", "/tasks/7/reopen"),
            ],
            id="reopens-a-done-task",
        ),
        pytest.param(
            [
                ("post", "/tasks/5/complete"),
                ("post", "/tasks/6/complete"),
                ("patch", "/tasks/9", {"due_date": "2026-12-31"}),
            ],
            id="also-edits-another-task",
        ),
    ],
)
def test_gate_rejects_near_misses(api, control, near_miss):
    for method, path, *body in near_miss:
        r = api.request(method.upper(), path, json=body[0] if body else None)
        r.raise_for_status()
    v = verdict(control)
    assert not v["passed"]
    assert v["reasons"]
