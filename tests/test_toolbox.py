"""The toolbox the gate's solutions act through (src/foundry/toolbox.py, 3.4d).

Against a small MCP server defined here, in process: names, the allowlist, what each kind of answer
becomes. One live test calls the to-do env's own stack, skipped when it is not running.
"""

from __future__ import annotations

import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent

from foundry.control import ControlError, EnvDoors, WorldClock
from foundry.task import RunSettings, Task, load_task
from foundry.toolbox import (
    ToolboxError,
    ToolboxInfra,
    ToolCallError,
    ToolNotAllowed,
    open_toolbox,
)

CLOCK = WorldClock(today="2027-03-15", time="18:30:00", world="w001")

server = MCPServer("demo")
DONE: list[int] = []


@server.tool()
def list_tasks(list: str | None = None) -> str:
    """List tasks."""
    import json

    return json.dumps({"today": "2027-03-15", "list": list, "tasks": [{"id": 5}]})


@server.tool()
def complete_task(task_id: int) -> str:
    """Complete a task."""
    if task_id != 5:
        raise ToolError(f"Error: no task with id {task_id}")
    DONE.append(task_id)
    return '{"id": 5, "done": true}'


@server.tool()
def delete_task(task_id: int) -> str:
    """Delete a task: on the server, never in the task's allowlist."""
    return "{}"


@server.tool()
def broken() -> str:
    """Our failure, marked as the env's servers mark it."""
    return CallToolResult(  # type: ignore[return-value]
        content=[TextContent(type="text", text="Error executing tool broken")],
        is_error=True,
        _meta={"sims/infra": {"kind": "backend_error", "detail": "GET /tasks: HTTP 500"}},
    )


@server.tool()
def chatty() -> str:
    """An answer that isn't JSON."""
    return "hello"


@server.tool()
async def slow() -> str:
    """Never answers in time."""
    await anyio.sleep(5)
    return "{}"


def task(*tools: str, env: str = "demo") -> Task:
    return Task(
        id=f"{env}/001",
        env=env,
        prompt="p",
        doors=("mcp",),
        tools=tuple(f"{env}__{t}" for t in tools),
        run=RunSettings(defer=True, max_tool_rounds=10),
        tags=(),
        dir=Path("."),
        hash="sha256:x",
    )


ALL = ("list_tasks", "complete_task", "broken", "chatty", "slow")


def test_a_tool_is_called_by_its_bare_or_its_prefixed_name_and_answers_json() -> None:
    DONE.clear()
    with open_toolbox(server, task(*ALL), CLOCK) as tools:
        assert tools.list_tasks(list="Home") == {
            "today": "2027-03-15",
            "list": "Home",
            "tasks": [{"id": 5}],
        }
        assert tools.call("demo__complete_task", task_id=5) == {"id": 5, "done": True}
        assert tools.calls == ["list_tasks", "complete_task"]
    assert DONE == [5]
    assert tools.today == date(2027, 3, 15) and tools.now == datetime(2027, 3, 15, 18, 30)


def test_a_tool_outside_the_allowlist_is_refused_and_remembered() -> None:
    with open_toolbox(server, task("list_tasks"), CLOCK) as tools:
        with pytest.raises(ToolNotAllowed, match="delete_task: not one of the task's tools"):
            tools.delete_task(task_id=5)
        with pytest.raises(ToolNotAllowed):
            tools.call("other__list_tasks")
        # a solution that catches the refusal is still caught: the gate reads `refused`
        assert tools.refused == ["delete_task", "other__list_tasks"]
        assert tools.calls == []


def test_an_allowed_tool_the_server_lacks_is_an_error_at_open() -> None:
    with (
        pytest.raises(ToolboxError, match="lacks the task's tools: add_tags"),
        open_toolbox(server, task("list_tasks", "add_tags"), CLOCK),
    ):
        pass


def test_arguments_go_by_name() -> None:
    with (
        open_toolbox(server, task(*ALL), CLOCK) as tools,
        pytest.raises(ToolboxError, match="pass arguments by name"),
    ):
        tools.complete_task(5)


def test_an_error_answer_is_the_solutions_mistake() -> None:
    with open_toolbox(server, task(*ALL), CLOCK) as tools:
        with pytest.raises(ToolCallError, match="complete_task: .*no task with id 7"):
            tools.complete_task(task_id=7)
        assert tools.infra is None


def test_an_answer_marked_infra_is_infra_and_stops_the_run() -> None:
    with open_toolbox(server, task(*ALL), CLOCK) as tools:
        with pytest.raises(ToolboxInfra, match="backend_error: GET /tasks: HTTP 500"):
            tools.broken()
        assert tools.infra is not None and tools.infra.kind == "backend_error"
        # once the env failed, nothing more is sent
        with pytest.raises(ToolboxInfra):
            tools.list_tasks()
        assert tools.calls == ["broken"]


def test_an_answer_that_is_not_json_is_an_error() -> None:
    with (
        open_toolbox(server, task(*ALL), CLOCK) as tools,
        pytest.raises(ToolboxError, match="chatty: the answer is not JSON: hello"),
    ):
        tools.chatty()


def test_a_tool_that_does_not_answer_in_time_is_infra() -> None:
    started = time.monotonic()
    with open_toolbox(server, task(*ALL), CLOCK, timeout_s=0.3) as tools:
        with pytest.raises(ToolboxInfra):
            tools.slow()
        assert tools.infra is not None
    assert time.monotonic() - started < 4


def test_a_door_that_does_not_answer_is_infra() -> None:
    with (
        pytest.raises(ToolboxInfra, match="unreachable: opening the MCP session: .*ConnectError"),
        open_toolbox("http://127.0.0.1:1/mcp", task("list_tasks"), CLOCK),
    ):
        pass


def test_a_tool_named_like_the_toolboxs_own_names_is_refused() -> None:
    with (
        pytest.raises(ToolboxError, match="clash with the toolbox's own names"),
        open_toolbox(server, task("today"), CLOCK),
    ):
        pass


def test_an_error_in_the_solution_passes_through_and_leaves_no_thread_behind() -> None:
    before = threading.active_count()
    for _ in range(3):
        with (
            pytest.raises(ZeroDivisionError),
            open_toolbox(server, task(*ALL), CLOCK) as tools,
        ):
            tools.list_tasks()
            1 / 0  # noqa: B018
    with pytest.raises(ToolboxError, match="not open"):
        tools.list_tasks()
    assert threading.active_count() == before


def test_the_envs_own_stack_answers_through_the_toolbox() -> None:
    """Live: todo/001's tools on the to-do env's own stack; only reads, so no lock is needed."""
    try:
        doors = EnvDoors.from_env("todo")
    except ControlError as err:
        pytest.skip(str(err))
    if not doors.health().ok:
        pytest.skip("the todo stack is not running")
    todo = load_task("todo/001")
    clock = doors.world_clock()
    with open_toolbox(doors.mcp_url, todo, clock) as tools:
        listing: dict[str, Any] = tools.list_tasks(list="Home")
        assert listing["today"] == clock.today
        assert all(t["list"] == "Home" for t in listing["tasks"])
        with pytest.raises(ToolNotAllowed):
            tools.get_task(task_id=1)
