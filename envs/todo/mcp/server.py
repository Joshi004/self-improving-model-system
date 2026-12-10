"""The agent's door to the to-do app: 14 MCP tools that call the backend API.

The list is frozen (D9): changing a tool is an env change, made only with the owner's OK, and
tests/tools_list.snapshot.json shows every change. A task offers the model only the tools its
task.yaml allows (the runner's bridge drops the others).

Never SQL: the agent obeys the same rules as a person using the UI, and every change it
makes is logged with actor "agent". The tool descriptions are all the model knows about the
app, so they are written like documentation, and errors say how to recover.

Two kinds of error:
- the agent's mistake (a bad id, a missing field): a ToolError whose text helps it recover;
- our failure (backend down, slow or broken, a bug here): every tool is `infra_guarded`, so
  the model sees only the SDK's usual "Error executing tool <name>", and the result carries
  `_meta["sims/infra"]`, which the runner reads to label the attempt INFRA. The harness never
  shows `_meta` to the model.
"""

from __future__ import annotations

import functools
import json
import logging
import os
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from pydantic import Field

BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8080")
api = httpx.Client(base_url=BACKEND_URL, headers={"X-Actor": "agent"}, timeout=10)
log = logging.getLogger("todo.mcp")

# The contract with foundry/runner/bridge.ts: do not rename.
INFRA_META = "sims/infra"


class InfraError(Exception):
    """The environment failed, not the agent."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def infra_result(tool: str, kind: str, detail: str) -> CallToolResult:
    # the same text the SDK gives the model for a crashed tool, so what it sees is unchanged
    return CallToolResult(
        content=[TextContent(type="text", text=f"Error executing tool {tool}")],
        is_error=True,
        _meta={INFRA_META: {"kind": kind, "detail": detail}},
    )


def infra_guarded(fn: Callable[..., str]) -> Callable[..., str]:
    """Wrap a tool so that our failures come back marked, and the agent's errors unchanged."""

    @functools.wraps(fn)
    def guarded(*args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except ToolError:
            raise
        except InfraError as e:
            log.warning("tool %s: %s", fn.__name__, e)
            return infra_result(fn.__name__, e.kind, e.detail)
        except Exception as e:  # a bug here is ours, not the agent's
            log.exception("tool %s crashed", fn.__name__)
            return infra_result(fn.__name__, "env_bug", e.__class__.__name__)

    return guarded


mcp = MCPServer(
    "todo",
    instructions=(
        "A personal to-do app. Tasks live in three lists: Work, Home and Errands. A task can have "
        "tags, a reminder and a checklist of subtasks. Dates and times are the user's local time."
    ),
)

Priority = Literal["low", "medium", "high"]
# The fields the agent always sees: timestamps (created, updated, completed) are never shown.
SHOWN = ("id", "list", "title", "due_date", "priority", "done")
TASK_ID = Field(description="The id of the task, from list_tasks")
SUBTASK_ID = Field(description="The id of the subtask, from get_task")
TAGS_HELP = "lowercase letters, digits and hyphens, e.g. phone or follow-up"


def _call(method: str, path: str, **kwargs: Any) -> Any:
    where = f"{method} {path}"
    try:
        r = api.request(method, path, **kwargs)
    except httpx.TimeoutException as e:  # before TransportError, which it subclasses
        raise InfraError("backend_timeout", f"{where}: {e.__class__.__name__}") from e
    except httpx.TransportError as e:
        raise InfraError("backend_unreachable", f"{where}: {e.__class__.__name__}") from e
    if r.status_code >= 500:
        raise InfraError("backend_error", f"{where}: HTTP {r.status_code}")
    try:
        body = r.json()
    except ValueError as e:
        raise InfraError("backend_error", f"{where}: HTTP {r.status_code}, not JSON") from e
    if r.status_code >= 400:
        detail = body.get("detail", r.text) if isinstance(body, dict) else r.text
        if isinstance(detail, list):  # a request-validation error: name the bad fields
            detail = "; ".join(
                f"{'.'.join(map(str, e['loc'][1:]))}: {e['msg'].removeprefix('Value error, ')}"
                for e in detail
            )
        if r.status_code == 404:
            if path.startswith("/subtasks/"):
                detail += ". Call get_task to see a task's subtasks and their ids."
            else:
                detail += ". Call list_tasks to see the valid task ids."
        raise ToolError(f"Error: {detail}")
    return body


def _local(value: str | None) -> str | None:
    """A world-local ISO date and time as the tools show it: YYYY-MM-DD HH:MM."""
    return value[:16].replace("T", " ") if value else None


def _brief(task: dict[str, Any]) -> dict[str, Any]:
    """A task as listed: the fixed fields, then notes, tags, reminder and subtasks when it has them."""
    shown = {k: task[k] for k in SHOWN}
    if task.get("notes"):
        shown["notes"] = task["notes"]
    if task.get("tags"):
        shown["tags"] = task["tags"]
    if task.get("remind_at"):
        shown["remind_at"] = _local(task["remind_at"])
    if task.get("subtasks"):
        subtasks = task["subtasks"]
        shown["subtasks"] = {"done": sum(s["done"] for s in subtasks), "total": len(subtasks)}
    return shown


def _full(task: dict[str, Any]) -> dict[str, Any]:
    """Everything about one task, its subtasks included."""
    return {
        **{k: task[k] for k in SHOWN},
        "notes": task["notes"],
        "tags": task["tags"],
        "remind_at": _local(task["remind_at"]),
        "subtasks": [{k: s[k] for k in ("id", "title", "done")} for s in task["subtasks"]],
    }


def _subtask(subtask: dict[str, Any]) -> dict[str, Any]:
    return {k: subtask[k] for k in ("id", "task_id", "title", "done")}


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


# --- tasks ------------------------------------------------------------------------------


@mcp.tool()
@infra_guarded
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
    tag: Annotated[str | None, Field(description="Only tasks with this tag")] = None,
) -> str:
    """List tasks, optionally filtered. Returns today's date, the current local time (now) and,
    for each task, its id, list, title, due date (YYYY-MM-DD, or null if it has none), priority
    and whether it is done; and, when it has them, its notes, tags, reminder (remind_at,
    YYYY-MM-DD HH:MM) and how many of its subtasks are done. A task is overdue when it is not
    done and its due date is before today. To see a task's subtasks, use get_task."""
    params = {
        "list": list,
        "done": done,
        "due_before": due_before,
        "priority": priority,
        "tag": tag,
    }
    params = {
        k: (str(v).lower() if isinstance(v, bool) else v)
        for k, v in params.items()
        if v is not None
    }
    tasks = _call("GET", "/tasks", params=params)
    clock = _call("GET", "/meta/today")
    return _dump(
        {
            "today": clock["today"],
            "now": _local(clock["now"]),
            "count": len(tasks),
            "tasks": [_brief(t) for t in tasks],
        }
    )


@mcp.tool()
@infra_guarded
def get_task(task_id: Annotated[int, TASK_ID]) -> str:
    """Everything about one task: its list, title, notes, due date, priority, whether it is done,
    its tags, its reminder (remind_at, YYYY-MM-DD HH:MM, or null) and its subtasks, each with
    its id, title and whether it is done."""
    return _dump(_full(_call("GET", f"/tasks/{task_id}")))


@mcp.tool()
@infra_guarded
def create_task(
    title: Annotated[str, Field(description="What needs doing, at most 200 characters")],
    list: Annotated[str, Field(description="The list to put it in: Work, Home or Errands")],
    due_date: Annotated[
        str | None, Field(description="Due date, YYYY-MM-DD; leave out for no date")
    ] = None,
    priority: Annotated[Priority, Field(description="low, medium or high")] = "medium",
    notes: Annotated[str, Field(description="Optional extra details")] = "",
    tags: Annotated[list[str] | None, Field(description=f"Optional tags: {TAGS_HELP}")] = None,
    remind_at: Annotated[
        str | None,
        Field(description="Optional reminder, a local date and time: YYYY-MM-DD HH:MM"),
    ] = None,
) -> str:
    """Create a new, open task. Returns the created task with its new id."""
    body: dict[str, Any] = {
        "title": title,
        "list": list,
        "due_date": due_date,
        "priority": priority,
        "notes": notes,
        "tags": tags or [],
        "remind_at": remind_at or None,
    }
    return _dump(_brief(_call("POST", "/tasks", json=body)))


@mcp.tool()
@infra_guarded
def update_task(
    task_id: Annotated[int, TASK_ID],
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
    remind_at: Annotated[
        str | None,
        Field(
            description="New reminder, a local date and time: YYYY-MM-DD HH:MM; an empty string "
            "removes the reminder"
        ),
    ] = None,
) -> str:
    """Change a task's title, list, due date, priority, notes or reminder. Only the fields you
    pass change. To mark a task done, use complete_task; to change its tags, use add_tags or
    remove_tags. Returns the updated task."""
    body: dict[str, Any] = {
        k: v
        for k, v in {"title": title, "list": list, "priority": priority, "notes": notes}.items()
        if v is not None
    }
    if due_date is not None:
        body["due_date"] = due_date or None
    if remind_at is not None:
        body["remind_at"] = remind_at or None
    if not body:
        raise ToolError(
            "Error: pass at least one field to change: title, list, due_date, priority, notes or "
            "remind_at."
        )
    return _dump(_brief(_call("PATCH", f"/tasks/{task_id}", json=body)))


@mcp.tool()
@infra_guarded
def complete_task(task_id: Annotated[int, TASK_ID]) -> str:
    """Mark one task as done. Its subtasks are left as they are. Completing a task that is
    already done changes nothing. Returns the task."""
    return _dump(_brief(_call("POST", f"/tasks/{task_id}/complete")))


@mcp.tool()
@infra_guarded
def reopen_task(task_id: Annotated[int, TASK_ID]) -> str:
    """Mark a finished task as not done again. Its subtasks are left as they are. Reopening a
    task that is not done changes nothing. Returns the task."""
    return _dump(_brief(_call("POST", f"/tasks/{task_id}/reopen")))


@mcp.tool()
@infra_guarded
def delete_task(task_id: Annotated[int, TASK_ID]) -> str:
    """Permanently delete a task, and its subtasks with it. This cannot be undone. To finish a
    task, use complete_task instead. Returns the deleted task."""
    return _dump(_brief(_call("DELETE", f"/tasks/{task_id}")))


# --- tags -------------------------------------------------------------------------------


@mcp.tool()
@infra_guarded
def add_tags(
    task_id: Annotated[int, TASK_ID],
    tags: Annotated[list[str], Field(description=f"The tags to add: {TAGS_HELP}")],
) -> str:
    """Add one or more tags to a task. A tag is up to 30 lowercase letters, digits and hyphens,
    and a task has at most 10. A tag the task already has is left as it is. Returns the task."""
    return _dump(_brief(_call("POST", f"/tasks/{task_id}/tags/add", json={"tags": tags})))


@mcp.tool()
@infra_guarded
def remove_tags(
    task_id: Annotated[int, TASK_ID],
    tags: Annotated[list[str], Field(description="The tags to remove")],
) -> str:
    """Remove one or more tags from a task. Removing a tag the task doesn't have is an error that
    lists the tags it has. Returns the task."""
    return _dump(_brief(_call("POST", f"/tasks/{task_id}/tags/remove", json={"tags": tags})))


# --- subtasks ---------------------------------------------------------------------------


@mcp.tool()
@infra_guarded
def add_subtask(
    task_id: Annotated[int, TASK_ID],
    title: Annotated[str, Field(description="What the step is, at most 200 characters")],
) -> str:
    """Add a subtask, one step of a task's checklist. It starts not done. Returns the new subtask
    with its id."""
    return _dump(_subtask(_call("POST", f"/tasks/{task_id}/subtasks", json={"title": title})))


@mcp.tool()
@infra_guarded
def complete_subtask(subtask_id: Annotated[int, SUBTASK_ID]) -> str:
    """Tick off one subtask. Its task is left as it is: to mark the task itself done, use
    complete_task. Ticking off a subtask that is already done changes nothing. Returns the
    subtask."""
    return _dump(_subtask(_call("POST", f"/subtasks/{subtask_id}/complete")))


@mcp.tool()
@infra_guarded
def reopen_subtask(subtask_id: Annotated[int, SUBTASK_ID]) -> str:
    """Untick one subtask, so it is not done again. Its task is left as it is. Returns the
    subtask."""
    return _dump(_subtask(_call("POST", f"/subtasks/{subtask_id}/reopen")))


@mcp.tool()
@infra_guarded
def rename_subtask(
    subtask_id: Annotated[int, SUBTASK_ID],
    title: Annotated[str, Field(description="The new title, at most 200 characters")],
) -> str:
    """Change a subtask's title. Returns the subtask."""
    return _dump(_subtask(_call("PATCH", f"/subtasks/{subtask_id}", json={"title": title})))


@mcp.tool()
@infra_guarded
def delete_subtask(subtask_id: Annotated[int, SUBTASK_ID]) -> str:
    """Permanently delete one subtask. Its task is left as it is. Returns the deleted
    subtask."""
    return _dump(_subtask(_call("DELETE", f"/subtasks/{subtask_id}")))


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
