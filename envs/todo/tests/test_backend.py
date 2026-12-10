"""Step 1 check: the backend's API, its rules and its activity log."""

from __future__ import annotations

from conftest import CONFIG


def test_seed_state(api):
    tasks = api.get("/tasks").json()
    assert len(tasks) == 18
    assert [lst["name"] for lst in api.get("/lists").json()] == ["Work", "Home", "Errands"]
    assert api.get("/activity").json() == []


def test_the_world_clock_comes_from_the_world(api):
    clock = api.get("/meta/today").json()
    assert clock == {"today": "2026-12-03", "now": "2026-12-03T10:00:00", "world": "w000"}
    # until 3.4b, control reads today from SIMS_TODAY: w000 must say the same date
    assert clock["today"] == CONFIG["SIMS_TODAY"]


def test_filters(api):
    home_overdue = api.get(
        "/tasks", params={"list": "home", "done": False, "due_before": "2026-12-03"}
    ).json()
    assert [t["id"] for t in home_overdue] == [5, 6]
    high = api.get("/tasks", params={"priority": "high"}).json()
    assert {t["id"] for t in high} == {1, 5, 7, 12, 14}
    urgent = api.get("/tasks", params={"tag": " URGENT "}).json()
    assert [t["id"] for t in urgent] == [1, 3, 7, 14]


def test_tasks_carry_their_subtasks_tags_and_reminder(api):
    task = api.get("/tasks/14").json()
    assert task["tags"] == ["bills", "urgent"]
    assert task["remind_at"] == "2026-12-18T09:00:00"
    assert [(s["id"], s["title"], s["done"]) for s in task["subtasks"]] == [
        (7, "Get three quotes", True),
        (8, "Compare prices", False),
    ]
    assert api.get("/tasks/4").json()["subtasks"] == []


def test_create_update_complete_delete_are_logged(api):
    created = api.post(
        "/tasks",
        json={"title": "Call plumber", "list": "Home", "due_date": "2026-12-05"},
        headers={"X-Actor": "ui"},
    )
    assert created.status_code == 201
    task = created.json()
    assert task["id"] == 19 and task["priority"] == "medium" and not task["done"]
    assert task["tags"] == [] and task["remind_at"] is None and task["subtasks"] == []

    updated = api.patch(f"/tasks/{task['id']}", json={"priority": "high", "due_date": None})
    assert updated.json()["priority"] == "high" and updated.json()["due_date"] is None

    done = api.post(f"/tasks/{task['id']}/complete", headers={"X-Actor": "agent"}).json()
    assert done["done"] and done["completed_at"]

    assert api.delete(f"/tasks/{task['id']}").status_code == 200
    assert api.get(f"/tasks/{task['id']}").status_code == 404

    log = api.get("/activity").json()  # newest first
    assert [(e["action"], e["actor"], e["row_table"], e["row_id"]) for e in log] == [
        ("delete", "api", "tasks", 19),
        ("complete", "agent", "tasks", 19),
        ("update", "api", "tasks", 19),
        ("create", "ui", "tasks", 19),
    ]
    assert log[1]["before"]["done"] is False and log[1]["after"]["done"] is True
    assert "subtasks" not in log[1]["after"]  # a task's log entry holds its own row only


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
    r = api.post("/subtasks/99/complete")
    assert r.status_code == 404 and "no subtask with id 99" in r.json()["detail"]


# --- tags -----------------------------------------------------------------------------


def test_tags_are_trimmed_lowercased_unique_and_sorted(api):
    task = api.post(
        "/tasks", json={"title": "x", "list": "Home", "tags": [" Phone", "urgent", "phone"]}
    ).json()
    assert task["tags"] == ["phone", "urgent"]
    added = api.post(f"/tasks/{task['id']}/tags/add", json={"tags": ["Follow-up", "urgent"]})
    assert added.json()["tags"] == ["follow-up", "phone", "urgent"]
    removed = api.post(f"/tasks/{task['id']}/tags/remove", json={"tags": ["PHONE"]})
    assert removed.json()["tags"] == ["follow-up", "urgent"]
    log = api.get("/activity").json()
    assert [(e["action"], e["row_table"]) for e in log] == [
        ("update", "tasks"),
        ("update", "tasks"),
        ("create", "tasks"),
    ]


def test_adding_a_tag_the_task_has_changes_nothing(api):
    before = api.get("/tasks/1").json()
    assert api.post("/tasks/1/tags/add", json={"tags": ["Urgent"]}).json() == before
    assert api.get("/activity").json() == []


def test_bad_tags_are_refused(api):
    r = api.post("/tasks/1/tags/add", json={"tags": ["two words"]})
    assert r.status_code == 422 and "'two words' is not a valid tag" in r.json()["detail"]
    r = api.post("/tasks/1/tags/add", json={"tags": [f"t{i}" for i in range(9)]})
    assert r.status_code == 422 and "at most 10 tags" in r.json()["detail"]
    r = api.post("/tasks/1/tags/remove", json={"tags": ["urgent", "home"]})
    assert r.status_code == 422
    assert r.json()["detail"] == "task 1 has no tag home; its tags are: finance, urgent"
    r = api.post("/tasks/4/tags/remove", json={"tags": ["x"]})
    assert r.json()["detail"] == "task 4 has no tag x; its tags are: none"
    assert api.get("/tasks/1").json()["tags"] == ["finance", "urgent"]


# --- reminders ------------------------------------------------------------------------


def test_reminders_are_set_and_cleared(api):
    task = api.post(
        "/tasks", json={"title": "x", "list": "Work", "remind_at": "2026-12-04 08:00"}
    ).json()
    assert task["remind_at"] == "2026-12-04T08:00:00"
    moved = api.patch(f"/tasks/{task['id']}", json={"remind_at": "2026-12-05T09:30"}).json()
    assert moved["remind_at"] == "2026-12-05T09:30:00"
    cleared = api.patch(f"/tasks/{task['id']}", json={"remind_at": None}).json()
    assert cleared["remind_at"] is None


def test_a_reminder_needs_a_whole_minute_and_no_time_zone(api):
    for bad in ("2026-12-04", "2026-12-04 08:00:30", "2026-12-04T08:00+02:00", "tomorrow 8am"):
        r = api.patch("/tasks/1", json={"remind_at": bad})
        assert r.status_code == 422, bad
        assert "YYYY-MM-DD HH:MM" in str(r.json()["detail"]), bad


# --- subtasks -------------------------------------------------------------------------


def test_subtasks_are_added_ticked_renamed_and_deleted_and_logged(api):
    sub = api.post(
        "/tasks/4/subtasks", json={"title": "List the pages"}, headers={"X-Actor": "agent"}
    )
    assert sub.status_code == 201
    sub = sub.json()
    assert sub == {"id": 11, "task_id": 4, "title": "List the pages", "done": False}
    assert api.post("/subtasks/11/complete").json()["done"] is True
    assert api.post("/subtasks/11/complete").json()["done"] is True  # again: no change
    assert api.post("/subtasks/11/reopen").json()["done"] is False
    assert api.patch("/subtasks/11", json={"title": "List the old pages"}).json()["title"] == (
        "List the old pages"
    )
    assert api.delete("/subtasks/11").status_code == 200
    assert api.get("/tasks/4").json()["subtasks"] == []

    log = api.get("/activity").json()
    assert [(e["action"], e["row_table"], e["row_id"], e["task_id"]) for e in log] == [
        ("delete", "subtasks", 11, 4),
        ("update", "subtasks", 11, 4),
        ("reopen", "subtasks", 11, 4),
        ("complete", "subtasks", 11, 4),
        ("create", "subtasks", 11, 4),
    ]
    assert log[-1]["actor"] == "agent"
    assert log[0]["before"] == {
        "id": 11,
        "task_id": 4,
        "title": "List the old pages",
        "done": False,
    }


def test_a_subtask_needs_a_task(api):
    r = api.post("/tasks/99/subtasks", json={"title": "x"})
    assert r.status_code == 404 and "no task with id 99" in r.json()["detail"]


def test_completing_or_reopening_a_task_leaves_its_subtasks_alone(api):
    some_open = api.get("/tasks/2").json()["subtasks"]
    assert api.post("/tasks/2/complete").json()["subtasks"] == some_open
    all_done = api.get("/tasks/13").json()["subtasks"]
    assert all(s["done"] for s in all_done)
    assert api.post("/tasks/13/reopen").json()["subtasks"] == all_done


def test_deleting_a_task_deletes_its_subtasks(api):
    api.delete("/tasks/13").raise_for_status()
    assert api.post("/subtasks/5/complete").status_code == 404
    log = api.get("/activity").json()
    assert [(e["action"], e["row_table"], e["row_id"]) for e in log] == [("delete", "tasks", 13)]
