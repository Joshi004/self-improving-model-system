"""Step 1 check: the backend's API, its rules and its activity log."""

from __future__ import annotations


def test_seed_state(api):
    tasks = api.get("/tasks").json()
    # 1-15: the base seed; 101-130: todo/002's Work tasks
    assert [t["id"] for t in tasks] == [*range(1, 16), *range(101, 131)]
    assert [lst["name"] for lst in api.get("/lists").json()] == ["Work", "Home", "Errands"]
    assert api.get("/meta/today").json() == {"today": "2026-12-03"}
    assert api.get("/activity").json() == []


def test_filters(api):
    home_overdue = api.get(
        "/tasks", params={"list": "home", "done": False, "due_before": "2026-12-03"}
    ).json()
    assert [t["id"] for t in home_overdue] == [5, 6]
    high = api.get("/tasks", params={"priority": "high"}).json()
    assert {t["id"] for t in high if t["id"] < 100} == {1, 5, 7, 12, 14}


def test_create_update_complete_delete_are_logged(api):
    created = api.post(
        "/tasks",
        json={"title": "Call plumber", "list": "Home", "due_date": "2026-12-05"},
        headers={"X-Actor": "ui"},
    )
    assert created.status_code == 201
    task = created.json()
    assert task["id"] == 131 and task["priority"] == "medium" and not task["done"]

    updated = api.patch(f"/tasks/{task['id']}", json={"priority": "high", "due_date": None})
    assert updated.json()["priority"] == "high" and updated.json()["due_date"] is None

    done = api.post(f"/tasks/{task['id']}/complete", headers={"X-Actor": "agent"}).json()
    assert done["done"] and done["completed_at"]

    assert api.delete(f"/tasks/{task['id']}").status_code == 200
    assert api.get(f"/tasks/{task['id']}").status_code == 404

    log = api.get("/activity").json()  # newest first
    assert [(e["action"], e["actor"]) for e in log] == [
        ("delete", "api"),
        ("complete", "agent"),
        ("update", "api"),
        ("create", "ui"),
    ]
    assert log[1]["before"]["done"] is False and log[1]["after"]["done"] is True


def test_completing_a_done_task_changes_nothing(api):
    before = api.get("/tasks/7").json()
    assert api.post("/tasks/7/complete").json() == before
    assert api.get("/activity").json() == []


def test_errors_help_recovery(api):
    r = api.post("/tasks/99/complete")
    assert r.status_code == 404 and "no task with id 99" in r.json()["detail"]
    r = api.post("/tasks", json={"title": "x", "list": "Garage"})
    assert r.status_code == 422 and "Work, Home, Errands" in r.json()["detail"]
    r = api.patch("/tasks/1", json={})
    assert r.status_code == 422 and "nothing to update" in r.json()["detail"]
