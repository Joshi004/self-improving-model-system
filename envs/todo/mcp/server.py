"""The agent's door to the to-do app: 5 MCP tools that call the backend API.

Never SQL: the agent obeys the same rules as a person using the UI, and every change it
makes is logged with actor "agent". The tool descriptions are all the model knows about the
app, so they are written like documentation, and errors say how to recover.
"""

from __future__ import annotations

import json
import os
from typing import Annotated, Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field

BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8080")
api = httpx.Client(base_url=BACKEND_URL, headers={"X-Actor": "agent"}, timeout=10)

mcp = MCPServer(
    "todo",
    instructions="A personal to-do app. Tasks live in three lists: Work, Home and Errands.",
)

Priority = Literal["low", "medium", "high"]
# The fields the agent sees: timestamps are left out to keep results short.
SHOWN = ("id", "list", "title", "due_date", "priority", "done")


def _call(method: str, path: str, **kwargs: Any) -> Any:
    r = api.request(method, path, **kwargs)
    if r.status_code >= 400:
        detail = r.json().get("detail", r.text)
        if isinstance(detail, list):  # a request-validation error: name the bad fields
            detail = "; ".join(f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg']}" for e in detail)
        if r.status_code == 404:
            detail += ". Call list_tasks to see the valid task ids."
        raise ToolError(f"Error: {detail}")
    return r.json()


def _brief(task: dict[str, Any]) -> dict[str, Any]:
    shown = {k: task[k] for k in SHOWN}
    if task.get("notes"):
        shown["notes"] = task["notes"]
    return shown


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


@mcp.tool()
def list_tasks(
    list: Annotated[
        str | None, Field(description="Only tasks in this list: Work, Home or Errands")
    ] = None,
    done: Annotated[
        bool | None, Field(description="true: only finished tasks; false: only open tasks")
    ] = None,
    due_before: Annotated[
        str | None, Field(description="Only tasks due strictly before this date, YYYY-MM-DD")
    ] = None,
    priority: Annotated[Priority | None, Field(description="Only tasks with this priority")] = None,
) -> str:
    """List tasks, optionally filtered. Returns today's date and, for each task, its id, list,
    title, due date (YYYY-MM-DD, or null if it has none), priority and whether it is done.
    A task is overdue when it is not done and its due date is before today."""
    params = {"list": list, "done": done, "due_before": due_before, "priority": priority}
    params = {
        k: (str(v).lower() if isinstance(v, bool) else v)
        for k, v in params.items()
        if v is not None
    }
    tasks = _call("GET", "/tasks", params=params)
    today = _call("GET", "/meta/today")["today"]
    return _dump({"today": today, "count": len(tasks), "tasks": [_brief(t) for t in tasks]})


@mcp.tool()
def create_task(
    title: Annotated[str, Field(description="What needs doing, at most 200 characters")],
    list: Annotated[str, Field(description="The list to put it in: Work, Home or Errands")],
    due_date: Annotated[
        str | None, Field(description="Due date, YYYY-MM-DD; leave out for no date")
    ] = None,
    priority: Annotated[Priority, Field(description="low, medium or high")] = "medium",
    notes: Annotated[str, Field(description="Optional extra details")] = "",
) -> str:
    """Create a new, open task. Returns the created task with its new id."""
    body = {
        "title": title,
        "list": list,
        "due_date": due_date,
        "priority": priority,
        "notes": notes,
    }
    return _dump(_brief(_call("POST", "/tasks", json=body)))


@mcp.tool()
def update_task(
    task_id: Annotated[int, Field(description="The id of the task, from list_tasks")],
    title: Annotated[str | None, Field(description="New title")] = None,
    list: Annotated[
        str | None, Field(description="Move it to this list: Work, Home or Errands")
    ] = None,
    due_date: Annotated[
        str | None, Field(description="New due date, YYYY-MM-DD; an empty string removes the date")
    ] = None,
    priority: Annotated[
        Priority | None, Field(description="New priority: low, medium or high")
    ] = None,
    notes: Annotated[str | None, Field(description="New notes; replaces the old notes")] = None,
) -> str:
    """Change a task's title, list, due date, priority or notes. Only the fields you pass
    change. To mark a task done, use complete_task instead. Returns the updated task."""
    body: dict[str, Any] = {
        k: v
        for k, v in {"title": title, "list": list, "priority": priority, "notes": notes}.items()
        if v is not None
    }
    if due_date is not None:
        body["due_date"] = due_date or None
    if not body:
        raise ToolError(
            "Error: pass at least one field to change: title, list, due_date, priority or notes."
        )
    return _dump(_brief(_call("PATCH", f"/tasks/{task_id}", json=body)))


@mcp.tool()
def complete_task(
    task_id: Annotated[int, Field(description="The id of the task, from list_tasks")],
) -> str:
    """Mark one task as done. Completing a task that is already done changes nothing.
    Returns the task."""
    return _dump(_brief(_call("POST", f"/tasks/{task_id}/complete")))


@mcp.tool()
def delete_task(
    task_id: Annotated[int, Field(description="The id of the task, from list_tasks")],
) -> str:
    """Permanently delete a task. This cannot be undone. To finish a task, use
    complete_task instead. Returns the deleted task."""
    return _dump(_brief(_call("DELETE", f"/tasks/{task_id}")))


if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=8000,
        # Host-header check (DNS-rebinding protection), allowing how it is really reached:
        # from the Mac via the published port, and from other containers by service name.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", "mcp:*"],
            allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
        ),
    )
