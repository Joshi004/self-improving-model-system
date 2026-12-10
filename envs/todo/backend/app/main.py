"""The to-do app's backend: the only code that writes the database.

The UI and the MCP server (the agent's door) both go through this API, so the same rules
apply to people and agents. Every write records an `activity` row naming its actor, taken
from the X-Actor header (the MCP server sends `agent`, the UI sends `ui`), and the table and
row it wrote (`tasks` or `subtasks`).

Times in the world are the world's local time, without a time zone: its clock
(`sims_world.now`, read on every request, since a reset can load another world) and reminders.
The timestamptz columns (created_at, updated_at, completed_at) are real-time bookkeeping.
"""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, BeforeValidator, Field

DATABASE_URL = os.environ["DATABASE_URL"]

Priority = Literal["low", "medium", "high"]
Actor = Literal["agent", "ui", "api"]

TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")
MAX_TAGS = 10
# A reminder is a date and a time of day, in whole minutes: "2026-12-04 08:00" (or with a T).
REMIND_AT = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:00)?$")

pool = ConnectionPool(DATABASE_URL, kwargs={"row_factory": dict_row}, open=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open(wait=True, timeout=30)
    yield
    pool.close()


app = FastAPI(title="To-do backend", version="2.0.0", lifespan=lifespan)


# --- models ---------------------------------------------------------------------------


def _remind_at(value: Any) -> Any:
    """Refuse what would be read as something else: a bare date (midnight), seconds, a time zone."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or not REMIND_AT.match(value.strip()):
        raise ValueError(
            "remind_at must be a date and a time in the world's local time, YYYY-MM-DD HH:MM "
            "(no seconds, no time zone)"
        )
    return value.strip()


RemindAt = Annotated[datetime | None, BeforeValidator(_remind_at)]


class TaskList(BaseModel):
    id: int
    name: str


class Subtask(BaseModel):
    id: int
    task_id: int
    title: str
    done: bool


class TaskRow(BaseModel):
    """A task's own row: what the activity log records for it."""

    id: int
    list: str
    title: str
    notes: str
    due_date: date | None
    priority: Priority
    done: bool
    tags: list[str]
    remind_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class Task(TaskRow):
    subtasks: list[Subtask]


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    list: str
    due_date: date | None = None
    priority: Priority = "medium"
    notes: str = ""
    tags: list[str] = Field(default=[], description="Normalised: trimmed, lowercased, sorted")
    remind_at: RemindAt = Field(default=None, description="World-local, YYYY-MM-DD HH:MM")


class TaskUpdate(BaseModel):
    # Only the fields sent change; due_date and remind_at may be sent as null to clear them.
    title: str | None = Field(default=None, min_length=1, max_length=200)
    list: str | None = None
    due_date: date | None = None
    priority: Priority | None = None
    notes: str | None = None
    remind_at: RemindAt = Field(default=None, description="World-local, YYYY-MM-DD HH:MM")


class Tags(BaseModel):
    tags: list[str] = Field(min_length=1)


class SubtaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class SubtaskUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)


class Activity(BaseModel):
    id: int
    at: datetime
    actor: Actor
    action: str
    row_table: Literal["tasks", "subtasks"]
    row_id: int
    task_id: int
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class WorldClock(BaseModel):
    today: date
    now: datetime  # the world's local date and time, fixed for the whole attempt
    world: str


# --- helpers --------------------------------------------------------------------------

TASK_SELECT = """
    SELECT t.id, l.name AS list, t.title, t.notes, t.due_date, t.priority, t.done, t.tags,
           t.remind_at, t.completed_at, t.created_at, t.updated_at
    FROM tasks t JOIN lists l ON l.id = t.list_id
"""


def _list_id(conn: Connection, name: str) -> int:
    rows = conn.execute("SELECT id, name FROM lists ORDER BY id").fetchall()
    for row in rows:
        if row["name"].lower() == name.strip().lower():
            return row["id"]
    valid = ", ".join(r["name"] for r in rows)
    raise HTTPException(422, f"no list named '{name}'; list must be one of: {valid}")


def _with_subtasks(conn: Connection, tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids = [t["id"] for t in tasks]
    rows = conn.execute(
        "SELECT id, task_id, title, done FROM subtasks WHERE task_id = ANY(%s) ORDER BY id", (ids,)
    ).fetchall()
    by_task: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_task.setdefault(row["task_id"], []).append(row)
    return [{**t, "subtasks": by_task.get(t["id"], [])} for t in tasks]


def _get(conn: Connection, task_id: int) -> dict[str, Any]:
    row = conn.execute(TASK_SELECT + " WHERE t.id = %s", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"no task with id {task_id}")
    return _with_subtasks(conn, [row])[0]


def _get_subtask(conn: Connection, subtask_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, task_id, title, done FROM subtasks WHERE id = %s", (subtask_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(404, f"no subtask with id {subtask_id}")
    return row


def _tags(values: list[str]) -> list[str]:
    """Trimmed, lowercased, unique and sorted; refused if not a valid tag."""
    tags = set()
    for value in values:
        tag = value.strip().lower()
        if not TAG.match(tag):
            raise HTTPException(
                422,
                f"'{value}' is not a valid tag: use 1 to 30 lowercase letters, digits or hyphens, "
                "starting with a letter or digit",
            )
        tags.add(tag)
    return sorted(tags)


def _check_tag_count(tags: list[str]) -> None:
    if len(tags) > MAX_TAGS:
        raise HTTPException(
            422, f"a task can have at most {MAX_TAGS} tags, this would be {len(tags)}"
        )


def _record(
    conn: Connection,
    actor: str,
    action: str,
    row_table: Literal["tasks", "subtasks"],
    row: dict[str, Any],
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    model = TaskRow if row_table == "tasks" else Subtask
    task_id = row["id"] if row_table == "tasks" else row["task_id"]

    def snapshot(value: dict[str, Any] | None) -> Jsonb | None:
        return Jsonb(model.model_validate(value).model_dump(mode="json")) if value else None

    conn.execute(
        "INSERT INTO activity (actor, action, row_table, row_id, task_id, before, after)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (actor, action, row_table, row["id"], task_id, snapshot(before), snapshot(after)),
    )


def _set_tags(
    conn: Connection, actor: str, before: dict[str, Any], tags: list[str]
) -> dict[str, Any]:
    if tags == before["tags"]:
        return before  # no change, no activity row
    conn.execute(
        "UPDATE tasks SET tags = %s, updated_at = now() WHERE id = %s", (tags, before["id"])
    )
    after = _get(conn, before["id"])
    _record(conn, actor, "update", "tasks", after, before, after)
    return after


def _set_subtask_done(subtask_id: int, done: bool, actor: str) -> dict[str, Any]:
    with pool.connection() as conn:
        before = _get_subtask(conn, subtask_id)
        if before["done"] == done:
            return before  # no change, no activity row
        conn.execute("UPDATE subtasks SET done = %s WHERE id = %s", (done, subtask_id))
        after = _get_subtask(conn, subtask_id)
        _record(conn, actor, "complete" if done else "reopen", "subtasks", after, before, after)
        return after


# --- routes: the world ----------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/meta/today")
def today() -> WorldClock:
    """The world's clock: its date, its local date and time, and its name."""
    with pool.connection() as conn:
        row = conn.execute("SELECT name, now FROM sims_world").fetchone()
    if row is None:
        raise HTTPException(500, "the world has no clock (sims_world is empty)")
    return WorldClock(today=row["now"].date(), now=row["now"], world=row["name"])


@app.get("/lists")
def get_lists() -> list[TaskList]:
    with pool.connection() as conn:
        return conn.execute("SELECT id, name FROM lists ORDER BY id").fetchall()


# --- routes: tasks --------------------------------------------------------------------


@app.get("/tasks")
def get_tasks(
    list: str | None = None,
    done: bool | None = None,
    due_before: date | None = Query(
        default=None, description="Only tasks due strictly before this date"
    ),
    priority: Priority | None = None,
    tag: str | None = Query(default=None, description="Only tasks with this tag"),
) -> list[Task]:
    where, params = [], []
    with pool.connection() as conn:
        if list is not None:
            where.append("t.list_id = %s")
            params.append(_list_id(conn, list))
        if done is not None:
            where.append("t.done = %s")
            params.append(done)
        if due_before is not None:
            where.append("t.due_date < %s")
            params.append(due_before)
        if priority is not None:
            where.append("t.priority = %s")
            params.append(priority)
        if tag is not None:
            where.append("%s = ANY(t.tags)")
            params.append(tag.strip().lower())
        sql = TASK_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.id"
        return _with_subtasks(conn, conn.execute(sql, params).fetchall())


@app.get("/tasks/{task_id}")
def get_task(task_id: int) -> Task:
    with pool.connection() as conn:
        return _get(conn, task_id)


@app.post("/tasks", status_code=201)
def create_task(body: TaskCreate, x_actor: Actor = Header(default="api")) -> Task:
    tags = _tags(body.tags)
    _check_tag_count(tags)
    with pool.connection() as conn:
        list_id = _list_id(conn, body.list)
        new_id = conn.execute(
            "INSERT INTO tasks (list_id, title, notes, due_date, priority, tags, remind_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
            (list_id, body.title, body.notes, body.due_date, body.priority, tags, body.remind_at),
        ).fetchone()["id"]
        after = _get(conn, new_id)
        _record(conn, x_actor, "create", "tasks", after, None, after)
        return after


@app.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate, x_actor: Actor = Header(default="api")) -> Task:
    sent = body.model_fields_set
    if not sent:
        raise HTTPException(
            422,
            "nothing to update; send at least one of: title, list, due_date, priority, notes, "
            "remind_at",
        )
    if "title" in sent and body.title is None:
        raise HTTPException(422, "title cannot be empty")
    if "priority" in sent and body.priority is None:
        raise HTTPException(422, "priority must be one of: low, medium, high")
    with pool.connection() as conn:
        before = _get(conn, task_id)
        sets, params = [], []
        if "list" in sent:
            if body.list is None:
                raise HTTPException(422, "list cannot be empty")
            sets.append("list_id = %s")
            params.append(_list_id(conn, body.list))
        for field in ("title", "notes", "due_date", "priority", "remind_at"):
            if field in sent:
                sets.append(f"{field} = %s")
                params.append(getattr(body, field) if field != "notes" else (body.notes or ""))
        sets.append("updated_at = now()")
        conn.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id = %s", (*params, task_id))
        after = _get(conn, task_id)
        _record(conn, x_actor, "update", "tasks", after, before, after)
        return after


@app.post("/tasks/{task_id}/complete")
def complete_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    """Its subtasks are left as they are."""
    with pool.connection() as conn:
        before = _get(conn, task_id)
        if before["done"]:
            return before  # already done: no change, no activity row
        conn.execute(
            "UPDATE tasks SET done = true, completed_at = now(), updated_at = now() WHERE id = %s",
            (task_id,),
        )
        after = _get(conn, task_id)
        _record(conn, x_actor, "complete", "tasks", after, before, after)
        return after


@app.post("/tasks/{task_id}/reopen")
def reopen_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    """Its subtasks are left as they are."""
    with pool.connection() as conn:
        before = _get(conn, task_id)
        if not before["done"]:
            return before
        conn.execute(
            "UPDATE tasks SET done = false, completed_at = NULL, updated_at = now() WHERE id = %s",
            (task_id,),
        )
        after = _get(conn, task_id)
        _record(conn, x_actor, "reopen", "tasks", after, before, after)
        return after


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    """Its subtasks go with it (ON DELETE CASCADE)."""
    with pool.connection() as conn:
        before = _get(conn, task_id)
        conn.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        _record(conn, x_actor, "delete", "tasks", before, before, None)
        return before


@app.post("/tasks/{task_id}/tags/add")
def add_tags(task_id: int, body: Tags, x_actor: Actor = Header(default="api")) -> Task:
    """A tag the task already has changes nothing."""
    with pool.connection() as conn:
        before = _get(conn, task_id)
        tags = sorted(set(before["tags"]) | set(_tags(body.tags)))
        _check_tag_count(tags)
        return _set_tags(conn, x_actor, before, tags)


@app.post("/tasks/{task_id}/tags/remove")
def remove_tags(task_id: int, body: Tags, x_actor: Actor = Header(default="api")) -> Task:
    """Removing a tag the task doesn't have is refused, naming the tags it has."""
    with pool.connection() as conn:
        before = _get(conn, task_id)
        removing = _tags(body.tags)
        absent = [t for t in removing if t not in before["tags"]]
        if absent:
            has = ", ".join(before["tags"]) if before["tags"] else "none"
            raise HTTPException(
                422, f"task {task_id} has no tag {', '.join(absent)}; its tags are: {has}"
            )
        return _set_tags(conn, x_actor, before, [t for t in before["tags"] if t not in removing])


# --- routes: subtasks -----------------------------------------------------------------


@app.post("/tasks/{task_id}/subtasks", status_code=201)
def add_subtask(
    task_id: int, body: SubtaskCreate, x_actor: Actor = Header(default="api")
) -> Subtask:
    with pool.connection() as conn:
        _get(conn, task_id)  # 404 if there is no such task
        new_id = conn.execute(
            "INSERT INTO subtasks (task_id, title) VALUES (%s, %s) RETURNING id",
            (task_id, body.title),
        ).fetchone()["id"]
        after = _get_subtask(conn, new_id)
        _record(conn, x_actor, "create", "subtasks", after, None, after)
        return after


@app.patch("/subtasks/{subtask_id}")
def rename_subtask(
    subtask_id: int, body: SubtaskUpdate, x_actor: Actor = Header(default="api")
) -> Subtask:
    with pool.connection() as conn:
        before = _get_subtask(conn, subtask_id)
        if before["title"] == body.title:
            return before  # no change, no activity row
        conn.execute("UPDATE subtasks SET title = %s WHERE id = %s", (body.title, subtask_id))
        after = _get_subtask(conn, subtask_id)
        _record(conn, x_actor, "update", "subtasks", after, before, after)
        return after


@app.post("/subtasks/{subtask_id}/complete")
def complete_subtask(subtask_id: int, x_actor: Actor = Header(default="api")) -> Subtask:
    return _set_subtask_done(subtask_id, True, x_actor)


@app.post("/subtasks/{subtask_id}/reopen")
def reopen_subtask(subtask_id: int, x_actor: Actor = Header(default="api")) -> Subtask:
    return _set_subtask_done(subtask_id, False, x_actor)


@app.delete("/subtasks/{subtask_id}")
def delete_subtask(subtask_id: int, x_actor: Actor = Header(default="api")) -> Subtask:
    with pool.connection() as conn:
        before = _get_subtask(conn, subtask_id)
        conn.execute("DELETE FROM subtasks WHERE id = %s", (subtask_id,))
        _record(conn, x_actor, "delete", "subtasks", before, before, None)
        return before


# --- routes: the log ------------------------------------------------------------------


@app.get("/activity")
def get_activity(
    after_id: int = Query(default=0, description="Only entries with a larger id"),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[Activity]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, at, actor, action, row_table, row_id, task_id, before, after FROM activity"
            " WHERE id > %s ORDER BY id DESC LIMIT %s",
            (after_id, limit),
        ).fetchall()
