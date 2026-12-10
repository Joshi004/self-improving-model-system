"""Step 3 check: the agent's door, called the way an MCP client (and the harness) calls it."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import httpx
from conftest import MCP_URL
from mcp import Client

TOOLS = {
    "list_tasks",
    "get_task",
    "create_task",
    "update_task",
    "complete_task",
    "reopen_task",
    "delete_task",
    "add_tags",
    "remove_tags",
    "add_subtask",
    "complete_subtask",
    "reopen_subtask",
    "rename_subtask",
    "delete_subtask",
}
# bookkeeping in real time, never shown to the model (D18)
HIDDEN = {"created_at", "updated_at", "completed_at"}
SNAPSHOT = Path(__file__).with_name("tools_list.snapshot.json")


def _run(coro):
    return asyncio.run(coro)


async def _list_tools():
    async with Client(MCP_URL) as client:
        return (await client.list_tools()).tools


async def _call(name: str, args: dict):
    async with Client(MCP_URL) as client:
        result = await client.call_tool(name, args)
        return result.is_error, result.content[0].text


def test_lists_the_documented_tools(api):
    tools = {t.name: t for t in _run(_list_tools())}
    assert set(tools) == TOOLS
    for tool in tools.values():
        assert len(tool.description) > 30, f"{tool.name} needs a real description"
    assert "overdue" in tools["list_tasks"].description
    assert "subtasks are left as they are" in tools["complete_task"].description
    assert "its subtasks with it" in tools["delete_task"].description
    assert tools["complete_task"].input_schema["required"] == ["task_id"]
    assert tools["complete_subtask"].input_schema["required"] == ["subtask_id"]


def test_list_and_complete_through_mcp(api):
    error, text = _run(
        _call("list_tasks", {"list": "Home", "done": False, "due_before": "2026-12-03"})
    )
    assert not error
    listed = json.loads(text)
    assert listed["today"] == "2026-12-03" and listed["now"] == "2026-12-03 10:00"
    assert [t["id"] for t in listed["tasks"]] == [5, 6]
    # what a task shows when it has them: notes, tags, a reminder, its subtasks counted
    assert listed["tasks"][0] == {
        "id": 5,
        "list": "Home",
        "title": "Pay electricity bill",
        "due_date": "2026-11-28",
        "priority": "high",
        "done": False,
        "notes": "Account number is on the last bill.",
        "tags": ["bills"],
        "remind_at": "2026-11-28 09:00",
    }
    error, text = _run(_call("list_tasks", {"tag": "urgent", "done": True}))
    assert [t["id"] for t in json.loads(text)["tasks"]] == [3, 7]
    assert json.loads(text)["tasks"][1]["subtasks"] == {"done": 1, "total": 1}

    error, text = _run(_call("complete_task", {"task_id": 5}))
    assert not error and json.loads(text)["done"] is True
    # The change is real, and logged as the agent's.
    assert api.get("/tasks/5").json()["done"] is True
    assert api.get("/activity").json()[0]["actor"] == "agent"


def test_errors_help_the_model_recover(api):
    error, text = _run(_call("complete_task", {"task_id": 99}))
    assert error and "no task with id 99" in text and "list_tasks" in text
    error, text = _run(_call("create_task", {"title": "x", "list": "Garage"}))
    assert error and "Work, Home, Errands" in text
    error, text = _run(_call("update_task", {"task_id": 1}))
    assert error and "at least one field" in text
    error, text = _run(_call("complete_subtask", {"subtask_id": 99}))
    assert error and "no subtask with id 99" in text and "get_task" in text
    error, text = _run(_call("remove_tags", {"task_id": 1, "tags": ["home"]}))
    assert error and "task 1 has no tag home; its tags are: finance, urgent" in text
    error, text = _run(_call("update_task", {"task_id": 1, "remind_at": "2026-12-04"}))
    assert error and "remind_at: remind_at must be a date and a time" in text


def test_get_task_shows_everything_about_one_task(api):
    error, text = _run(_call("get_task", {"task_id": 14}))
    assert not error
    assert json.loads(text) == {
        "id": 14,
        "list": "Errands",
        "title": "Renew car insurance",
        "due_date": "2026-12-20",
        "priority": "high",
        "done": False,
        "notes": "",
        "tags": ["bills", "urgent"],
        "remind_at": "2026-12-18 09:00",
        "subtasks": [
            {"id": 7, "title": "Get three quotes", "done": True},
            {"id": 8, "title": "Compare prices", "done": False},
        ],
    }


def test_tags_reminders_and_subtasks_through_mcp(api):
    error, text = _run(
        _call(
            "create_task",
            {
                "title": "Call the plumber",
                "list": "Home",
                "due_date": "2026-12-11",
                "tags": ["Phone"],
                "remind_at": "2026-12-11 09:00",
            },
        )
    )
    assert not error
    task = json.loads(text)
    assert task["tags"] == ["phone"] and task["remind_at"] == "2026-12-11 09:00"
    error, text = _run(_call("add_tags", {"task_id": task["id"], "tags": ["urgent"]}))
    assert json.loads(text)["tags"] == ["phone", "urgent"]
    error, text = _run(_call("update_task", {"task_id": task["id"], "remind_at": ""}))
    assert "remind_at" not in json.loads(text)
    error, text = _run(_call("add_subtask", {"task_id": task["id"], "title": "Find the number"}))
    sub = json.loads(text)
    assert sub == {"id": 11, "task_id": task["id"], "title": "Find the number", "done": False}
    error, text = _run(_call("complete_subtask", {"subtask_id": 11}))
    assert json.loads(text)["done"] is True
    error, text = _run(
        _call("rename_subtask", {"subtask_id": 11, "title": "Find the plumber's number"})
    )
    assert json.loads(text)["title"] == "Find the plumber's number"
    error, text = _run(_call("reopen_subtask", {"subtask_id": 11}))
    assert json.loads(text)["done"] is False
    error, text = _run(_call("delete_subtask", {"subtask_id": 11}))
    assert not error
    error, text = _run(_call("reopen_task", {"task_id": 13}))
    assert json.loads(text)["done"] is False
    assert [e["actor"] for e in api.get("/activity").json()] == ["agent"] * 9


def test_no_tool_shows_timestamps(api):
    """Timestamps are real-time bookkeeping: the model sees only the world's date and time."""
    calls = [
        ("list_tasks", {}),
        ("get_task", {"task_id": 2}),
        ("create_task", {"title": "x", "list": "Work"}),
        ("update_task", {"task_id": 1, "priority": "low"}),
        ("complete_task", {"task_id": 1}),
        ("reopen_task", {"task_id": 1}),
        ("add_tags", {"task_id": 1, "tags": ["x"]}),
        ("remove_tags", {"task_id": 1, "tags": ["x"]}),
        ("add_subtask", {"task_id": 1, "title": "x"}),
        ("complete_subtask", {"subtask_id": 1}),
        ("reopen_subtask", {"subtask_id": 1}),
        ("rename_subtask", {"subtask_id": 1, "title": "y"}),
        ("delete_subtask", {"subtask_id": 1}),
        ("delete_task", {"task_id": 2}),
    ]
    assert {name for name, _ in calls} == TOOLS

    def keys(value):
        if isinstance(value, dict):
            return set(value) | {k for v in value.values() for k in keys(v)}
        if isinstance(value, list):
            return {k for v in value for k in keys(v)}
        return set()

    for name, args in calls:
        error, text = _run(_call(name, args))
        assert not error, (name, text)
        assert not keys(json.loads(text)) & HIDDEN, name


def test_update_can_clear_the_due_date(api):
    error, text = _run(_call("update_task", {"task_id": 2, "due_date": ""}))
    assert not error and json.loads(text)["due_date"] is None


def test_tools_list_matches_snapshot(api):
    """What the model is shown must not change by accident.

    After a deliberate tool change: SIMS_UPDATE_SNAPSHOTS=1 uv run pytest -k snapshot
    """
    listed = sorted(
        (t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in _run(_list_tools())),
        key=lambda t: t["name"],
    )
    if os.environ.get("SIMS_UPDATE_SNAPSHOTS") == "1":
        SNAPSHOT.write_text(json.dumps(listed, indent=2, ensure_ascii=False) + "\n")
    assert listed == json.loads(SNAPSHOT.read_text())


def test_harness_protocol_version_is_accepted(api):
    """qvac-harness's McpPlugin speaks protocol 2025-03-26 (plugins/mcp/protocol.ts)."""
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "sims-test", "version": "0"},
        },
    }
    r = httpx.post(MCP_URL, json=init, headers=headers, timeout=10)
    assert r.status_code == 200, r.text
    assert "2025-03-26" in r.text
    assert r.headers.get("mcp-session-id")
