"""The MCP client the gate's solutions act through (docs/implementation/phase-3.md, 3.4d).

A task's `solution.py` (`solve(tools)` and its `wrong_<trap>(tools)`) does the task through the same MCP
tools the model is offered, and only those: the task's allowlist (task.yaml `tools`). The toolbox is
that `tools`:

    with open_toolbox(doors.mcp_url, task, clock) as tools:
        listing = tools.list_tasks(list="Home", done=False)     # the tool's JSON answer, parsed
        tools.complete_task(task_id=5)
        tools.today, tools.now                                   # the world's clock, as the stamp shows it

  - Names: `list_tasks` or `todo__list_tasks` (as the model sees it); the call goes out with the bare
    name, as the harness's MCP plugin sends it. Arguments are keywords only.
  - One MCP session per solution run, from the host through the stack's published MCP port.
  - A tool outside the allowlist is refused (ToolNotAllowed). An allowed tool the server doesn't list
    is a ToolboxError at open: the task and the env don't match.
  - An answer marked `_meta["sims/infra"]` (envs/<env>/mcp/server.py), a door that doesn't answer, or a
    timeout is ToolboxInfra: the gate retries the run once. Any other error answer is a ToolCallError,
    and an answer that isn't JSON a ToolboxError: the solution or the env is wrong, never "trap present".
  - What happened is kept on the toolbox (`calls`, `infra`, `refused`), so a solution that catches the
    exception is still caught by the gate.

`mcp.Client` is async; the toolbox runs it in an anyio blocking portal (a thread with its own event
loop) so solutions are plain functions.
"""

from __future__ import annotations

import json
from contextlib import ExitStack, suppress
from datetime import date, datetime
from functools import partial
from types import TracebackType
from typing import Any, Self

from anyio.from_thread import BlockingPortal, start_blocking_portal
from mcp import Client

from foundry.control import WorldClock
from foundry.task import Task

TIMEOUT_S = 10.0
# The contract with envs/<env>/mcp/server.py and foundry/runner/bridge.ts: do not rename.
INFRA_META = "sims/infra"


class ToolboxError(RuntimeError):
    """The solution, the task or the env is wrong: a gate error, never a verdict."""


class ToolNotAllowed(ToolboxError):
    """A tool outside the task's allowlist."""


class ToolCallError(ToolboxError):
    """A tool answered with an error: a solution's own mistake (a bad id, a bad argument)."""


class ToolboxInfra(RuntimeError):
    """The env failed, not the solution: an answer marked sims/infra, no answer, or a timeout."""

    def __init__(self, kind: str, detail: str) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


class Toolbox:
    """`tools` in a solution. Open it with `with`; see the module docstring."""

    def __init__(
        self, target: Any, task: Task, clock: WorldClock, *, timeout_s: float = TIMEOUT_S
    ) -> None:
        self.env = task.env
        self.allowed = tuple(t.removeprefix(f"{task.env}__") for t in task.tools)
        self.today: date = date.fromisoformat(clock.today)
        self.now: datetime = datetime.fromisoformat(clock.now)
        self.calls: list[str] = []
        self.infra: ToolboxInfra | None = None
        self.refused: list[str] = []
        self._target = target
        self._timeout_s = timeout_s
        self._stack: ExitStack | None = None
        self._portal: BlockingPortal | None = None
        self._client: Client | None = None

    def __enter__(self) -> Self:
        clash = sorted(n for n in self.allowed if n in RESERVED)
        if clash:
            raise ToolboxError(f"tools named {', '.join(clash)} clash with the toolbox's own names")
        stack = ExitStack()
        try:
            self._portal = stack.enter_context(start_blocking_portal())
            client = Client(self._target, read_timeout_seconds=self._timeout_s)
            self._client = stack.enter_context(self._portal.wrap_async_context_manager(client))
            listed = self._list_tools()
        except BaseException as err:
            _close_quietly(stack)
            if isinstance(err, (ToolboxError, ToolboxInfra)) or not isinstance(err, Exception):
                raise
            raise self._fail("unreachable", f"opening the MCP session: {_error_text(err)}") from err
        self._stack = stack
        missing = [n for n in self.allowed if n not in listed]
        if missing:
            self.__exit__(None, None, None)
            raise ToolboxError(f"the env's MCP server lacks the task's tools: {', '.join(missing)}")
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        stack, self._stack = self._stack, None
        if stack is None:
            return
        try:
            stack.__exit__(exc_type, exc, tb)
        except Exception as err:
            if exc_type is None:  # closing failed after a clean run: the door, not the solution
                raise self._fail("unreachable", f"closing the session: {_error_text(err)}") from err

    def call(self, name: str, /, **args: Any) -> Any:
        """Call a tool by name (bare or `<env>__`-prefixed) with keyword arguments; its parsed answer."""
        bare = name.removeprefix(f"{self.env}__")
        if bare not in self.allowed:
            self.refused.append(name)
            raise ToolNotAllowed(f"{name}: not one of the task's tools ({', '.join(self.allowed)})")
        if self._client is None or self._portal is None or self._stack is None:
            raise ToolboxError("the toolbox is not open: use `with open_toolbox(...) as tools`")
        if self.infra is not None:
            raise self.infra
        self.calls.append(bare)
        try:
            result = self._portal.call(self._client.call_tool, bare, args)
        except Exception as err:
            raise self._fail("unreachable", f"{bare}: {_error_text(err)}") from err
        marker = (result.meta or {}).get(INFRA_META)
        if isinstance(marker, dict):
            raise self._fail(str(marker.get("kind", "unknown")), str(marker.get("detail", "")))
        text = "".join(getattr(c, "text", "") for c in result.content)
        if result.is_error:
            raise ToolCallError(f"{bare}: {text[:300]}")
        try:
            return json.loads(text)
        except ValueError as err:
            raise ToolboxError(f"{bare}: the answer is not JSON: {text[:200]}") from err

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):
            raise AttributeError(name)

        def tool(*positional: Any, **args: Any) -> Any:
            if positional:
                raise ToolboxError(f"{name}: pass arguments by name, as the model does")
            return self.call(name, **args)

        return tool

    def _list_tools(self) -> set[str]:
        assert self._portal is not None and self._client is not None
        names: set[str] = set()
        cursor: str | None = None
        while True:
            page = self._portal.call(partial(self._client.list_tools, cursor=cursor))
            names.update(t.name for t in page.tools)
            cursor = page.next_cursor
            if not cursor:
                return names

    def _fail(self, kind: str, detail: str) -> ToolboxInfra:
        err = ToolboxInfra(kind, detail)
        if self.infra is None:
            self.infra = err
        return err


# the toolbox's own attribute names: a tool can't take one of them
RESERVED = frozenset({"call", "today", "now", "calls", "infra", "refused", "env", "allowed"})


def open_toolbox(
    target: Any, task: Task, clock: WorldClock, *, timeout_s: float = TIMEOUT_S
) -> Toolbox:
    """A toolbox for one solution run; `target` is the MCP URL (or an MCPServer, in tests)."""
    return Toolbox(target, task, clock, timeout_s=timeout_s)


def _close_quietly(stack: ExitStack) -> None:
    with suppress(Exception):  # already failing: the first error is the one to report
        stack.close()


def _error_text(err: BaseException) -> str:
    """The error, or the errors an exception group holds (anyio wraps a refused connection in one)."""
    if isinstance(err, BaseExceptionGroup):
        return "; ".join(_error_text(e) for e in err.exceptions)
    message = str(err)
    return f"{type(err).__name__}: {message}" if message else type(err).__name__
