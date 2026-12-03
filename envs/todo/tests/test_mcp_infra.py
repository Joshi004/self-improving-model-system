"""The MCP server tells our failures apart from the agent's (docs/04, B1).

In-process: the server module is loaded here and its backend client is swapped for a fake,
so no stack is needed. The model sees only the text; the runner reads `_meta["sims/infra"]`.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from mcp import Client

SERVER_PY = Path(__file__).resolve().parents[1] / "mcp" / "server.py"
SNAPSHOT = Path(__file__).with_name("tools_list.snapshot.json")


def _load_server():
    spec = importlib.util.spec_from_file_location("todo_mcp_server", SERVER_PY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


server = _load_server()


@pytest.fixture
def backend(monkeypatch) -> Callable[[Callable[[httpx.Request], httpx.Response]], None]:
    def use(handler: Callable[[httpx.Request], httpx.Response]) -> None:
        fake = httpx.Client(base_url="http://backend", transport=httpx.MockTransport(handler))
        monkeypatch.setattr(server, "api", fake)

    return use


def _call(name: str, args: dict):
    async def go():
        async with Client(server.mcp) as client:
            return await client.call_tool(name, args)

    return asyncio.run(go())


def _infra(result) -> dict | None:
    return (result.meta or {}).get(server.INFRA_META)


def _raise(exc: Exception):
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc

    return handler


def test_guard_leaves_the_tool_list_unchanged():
    async def go():
        async with Client(server.mcp) as client:
            return (await client.list_tools()).tools

    listed = sorted(
        (t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in asyncio.run(go())),
        key=lambda t: t["name"],
    )
    assert listed == json.loads(SNAPSHOT.read_text())


@pytest.mark.parametrize(
    ("failure", "kind"),
    [
        (_raise(httpx.ConnectError("refused")), "backend_unreachable"),
        (_raise(httpx.ReadTimeout("slow")), "backend_timeout"),
        (lambda r: httpx.Response(500, json={"detail": "boom"}), "backend_error"),
        (lambda r: httpx.Response(502, text="<html>bad gateway</html>"), "backend_error"),
        (lambda r: httpx.Response(200, text="not json"), "backend_error"),
        (lambda r: httpx.Response(404, text="<html>not found</html>"), "backend_error"),
    ],
)
def test_backend_failures_are_marked(backend, failure, kind):
    backend(failure)
    result = _call("complete_task", {"task_id": 5})
    assert result.is_error
    assert result.content[0].text == "Error executing tool complete_task"
    marker = _infra(result)
    assert marker and marker["kind"] == kind and "POST /tasks/5/complete" in marker["detail"]


def test_agent_mistakes_are_not_marked(backend):
    backend(lambda r: httpx.Response(404, json={"detail": "no task with id 99"}))
    result = _call("complete_task", {"task_id": 99})
    assert result.is_error and _infra(result) is None
    assert "no task with id 99" in result.content[0].text and "list_tasks" in result.content[0].text


def test_tool_errors_raised_by_the_tool_are_not_marked(backend):
    backend(lambda r: httpx.Response(200, json={}))
    result = _call("update_task", {"task_id": 1})
    assert result.is_error and _infra(result) is None
    assert "at least one field" in result.content[0].text


def test_bad_arguments_are_not_marked(backend):
    backend(lambda r: httpx.Response(200, json={}))
    result = _call("complete_task", {"task_id": "five"})
    assert result.is_error and _infra(result) is None


def test_a_bug_in_the_server_is_marked(backend):
    # a backend answer the tool cannot read (no "done" field) crashes _brief
    backend(lambda r: httpx.Response(200, json={"id": 5}))
    result = _call("complete_task", {"task_id": 5})
    assert result.is_error
    assert result.content[0].text == "Error executing tool complete_task"
    assert _infra(result) == {"kind": "env_bug", "detail": "KeyError"}


def test_success_is_unchanged(backend):
    task = {
        "id": 5,
        "list": "Home",
        "title": "t",
        "due_date": None,
        "priority": "low",
        "done": True,
    }
    backend(lambda r: httpx.Response(200, json=task))
    result = _call("complete_task", {"task_id": 5})
    assert not result.is_error and _infra(result) is None
    assert json.loads(result.content[0].text) == task
