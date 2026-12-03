"""The to-do app's backend: the only code that writes the database.

The UI and the MCP server (the agent's door) both go through this API, so the same rules
apply to people and agents. Every write records an `activity` row naming its actor, taken
from the X-Actor header (the MCP server sends `agent`, the UI sends `ui`).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Any, Literal

from fastapi import FastAPI, Header, HTTPException, Query
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool
from pydantic import BaseModel, Field

DATABASE_URL = os.environ["DATABASE_URL"]
# The world's fixed "today", so overdue means the same thing in every attempt.
TODAY = date.fromisoformat(os.environ.get("SIMS_TODAY", "2026-12-03"))

Priority = Literal["low", "medium", "high"]
Actor = Literal["agent", "ui", "api"]

pool = ConnectionPool(DATABASE_URL, kwargs={"row_factory": dict_row}, open=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open(wait=True, timeout=30)
    yield
    pool.close()


app = FastAPI(title="To-do backend", version="1.0.0", lifespan=lifespan)


# --- models ---------------------------------------------------------------------------


class TaskList(BaseModel):
    id: int
    name: str


class Task(BaseModel):
    id: int
    list: str
    title: str
    notes: str
    due_date: date | None
    priority: Priority
    done: bool
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    list: str
    due_date: date | None = None
    priority: Priority = "medium"
    notes: str = ""


class TaskUpdate(BaseModel):
    # Only the fields sent change; due_date may be sent as null to clear it.
    title: str | None = Field(default=None, min_length=1, max_length=200)
    list: str | None = None
    due_date: date | None = None
    priority: Priority | None = None
    notes: str | None = None


class Activity(BaseModel):
    id: int
    at: datetime
    actor: Actor
    action: str
    task_id: int
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class Today(BaseModel):
    today: date


# --- helpers --------------------------------------------------------------------------

TASK_SELECT = """
    SELECT t.id, l.name AS list, t.title, t.notes, t.due_date, t.priority, t.done,
           t.completed_at, t.created_at, t.updated_at
    FROM tasks t JOIN lists l ON l.id = t.list_id
"""


def _list_id(conn: Connection, name: str) -> int:
    rows = conn.execute("SELECT id, name FROM lists ORDER BY id").fetchall()
    for row in rows:
        if row["name"].lower() == name.strip().lower():
            return row["id"]
    valid = ", ".join(r["name"] for r in rows)
    raise HTTPException(422, f"no list named '{name}'; list must be one of: {valid}")


def _get(conn: Connection, task_id: int) -> dict[str, Any]:
    row = conn.execute(TASK_SELECT + " WHERE t.id = %s", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"no task with id {task_id}")
    return row


def _snapshot(row: dict[str, Any]) -> Jsonb:
    return Jsonb(Task.model_validate(row).model_dump(mode="json"))


def _record(
    conn: Connection,
    actor: str,
    action: str,
    task_id: int,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> None:
    conn.execute(
        "INSERT INTO activity (actor, action, task_id, before, after) VALUES (%s, %s, %s, %s, %s)",
        (
            actor,
            action,
            task_id,
            _snapshot(before) if before else None,
            _snapshot(after) if after else None,
        ),
    )


# --- routes ---------------------------------------------------------------------------


@app.get("/health")
def health() -> dict[str, str]:
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/meta/today")
def today() -> Today:
    return Today(today=TODAY)


@app.get("/lists")
def get_lists() -> list[TaskList]:
    with pool.connection() as conn:
        return conn.execute("SELECT id, name FROM lists ORDER BY id").fetchall()


@app.get("/tasks")
def get_tasks(
    list: str | None = None,
    done: bool | None = None,
    due_before: date | None = Query(
        default=None, description="Only tasks due strictly before this date"
    ),
    priority: Priority | None = None,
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
        sql = TASK_SELECT + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.id"
        return conn.execute(sql, params).fetchall()


@app.get("/tasks/{task_id}")
def get_task(task_id: int) -> Task:
    with pool.connection() as conn:
        return _get(conn, task_id)


@app.post("/tasks", status_code=201)
def create_task(body: TaskCreate, x_actor: Actor = Header(default="api")) -> Task:
    with pool.connection() as conn:
        list_id = _list_id(conn, body.list)
        new_id = conn.execute(
            "INSERT INTO tasks (list_id, title, notes, due_date, priority)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (list_id, body.title, body.notes, body.due_date, body.priority),
        ).fetchone()["id"]
        after = _get(conn, new_id)
        _record(conn, x_actor, "create", new_id, None, after)
        return after


@app.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate, x_actor: Actor = Header(default="api")) -> Task:
    sent = body.model_fields_set
    if not sent:
        raise HTTPException(
            422, "nothing to update; send at least one of: title, list, due_date, priority, notes"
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
        for field in ("title", "notes", "due_date", "priority"):
            if field in sent:
                sets.append(f"{field} = %s")
                params.append(getattr(body, field) if field != "notes" else (body.notes or ""))
        sets.append("updated_at = now()")
        conn.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id = %s", (*params, task_id))
        after = _get(conn, task_id)
        _record(conn, x_actor, "update", task_id, before, after)
        return after


@app.post("/tasks/{task_id}/complete")
def complete_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    with pool.connection() as conn:
        before = _get(conn, task_id)
        if before["done"]:
            return before  # already done: no change, no activity row
        conn.execute(
            "UPDATE tasks SET done = true, completed_at = now(), updated_at = now() WHERE id = %s",
            (task_id,),
        )
        after = _get(conn, task_id)
        _record(conn, x_actor, "complete", task_id, before, after)
        return after


@app.post("/tasks/{task_id}/reopen")
def reopen_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    with pool.connection() as conn:
        before = _get(conn, task_id)
        if not before["done"]:
            return before
        conn.execute(
            "UPDATE tasks SET done = false, completed_at = NULL, updated_at = now() WHERE id = %s",
            (task_id,),
        )
        after = _get(conn, task_id)
        _record(conn, x_actor, "reopen", task_id, before, after)
        return after


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int, x_actor: Actor = Header(default="api")) -> Task:
    with pool.connection() as conn:
        before = _get(conn, task_id)
        conn.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
        _record(conn, x_actor, "delete", task_id, before, None)
        return before


@app.get("/activity")
def get_activity(
    after_id: int = Query(default=0, description="Only entries with a larger id"),
    limit: int = Query(default=50, ge=1, le=500),
) -> list[Activity]:
    with pool.connection() as conn:
        return conn.execute(
            "SELECT id, at, actor, action, task_id, before, after FROM activity"
            " WHERE id > %s ORDER BY id DESC LIMIT %s",
            (after_id, limit),
        ).fetchall()
