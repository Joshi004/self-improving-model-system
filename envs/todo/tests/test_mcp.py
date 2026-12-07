"""Step 3 check: the agent's door, called the way an MCP client (and the harness) calls it."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import httpx
from conftest import MCP_URL
from mcp import Client

TOOLS = {"list_tasks", "get_task", "create_task", "update_task", "complete_task", "delete_task"}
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


def test_lists_six_documented_tools(api):
    tools = {t.name: t for t in _run(_list_tools())}
    assert set(tools) == TOOLS
    for tool in tools.values():
        assert len(tool.description) > 30, f"{tool.name} needs a real description"
    assert "overdue" in tools["list_tasks"].description
    assert tools["complete_task"].input_schema["required"] == ["task_id"]


def test_list_and_complete_through_mcp(api):
    error, text = _run(
        _call("list_tasks", {"list": "Home", "done": False, "due_before": "2026-12-03"})
    )
    assert not error
    listed = json.loads(text)
    assert listed["today"] == "2026-12-03"
    assert [t["id"] for t in listed["tasks"]] == [5, 6]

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


def test_long_notes_are_previewed_and_read_whole_with_get_task(api):
    full = api.get("/tasks/101").json()["notes"]
    assert len(full) > 1000
    error, text = _run(_call("list_tasks", {"list": "Work"}))
    assert not error
    listed = {t["id"]: t for t in json.loads(text)["tasks"]}
    assert len(listed[101]["notes"]) <= 80 and listed[101]["notes"].endswith("…")
    assert listed[1]["notes"] == "Numbers are in the shared sheet.", "a short note is shown whole"

    error, text = _run(_call("get_task", {"task_id": 101}))
    assert not error and json.loads(text)["notes"] == full
    error, text = _run(_call("complete_task", {"task_id": 101}))
    assert not error and json.loads(text)["notes"].endswith("…"), "writes do not echo long notes"

    error, text = _run(_call("get_task", {"task_id": 999}))
    assert error and "no task with id 999" in text and "list_tasks" in text


def test_update_can_clear_the_due_date(api):
    error, text = _run(_call("update_task", {"task_id": 2, "due_date": ""}))
    assert not error and json.loads(text)["due_date"] is None


def test_tools_list_matches_snapshot(api):
    """What the model is shown must not change by accident (docs/04, B1 and B3).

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
