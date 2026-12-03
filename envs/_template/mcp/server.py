"""APP's agent door: MCP tools that call the backend API (never SQL).

Tool design rules (notes02 §9): mirror what a UI user can do; write descriptions like
documentation; errors say how to recover; 3-6 tools, sized sensibly.
See envs/todo/mcp/server.py for the full pattern (_call, ToolError, Annotated Field docs).

Infra rule (docs/04, B1), required: every tool is `@infra_guarded`, and every backend request
goes through `_call`. The agent's mistakes raise ToolError (text it can recover from); our
failures (backend down, slow, 5xx, unreadable answer, a bug here) come back as the SDK's usual
"Error executing tool <name>" plus `_meta["sims/infra"]`, which the runner reads to label the
attempt INFRA. Keep this block as it is.
"""

from __future__ import annotations

import functools
import logging
import os
from collections.abc import Callable
from typing import Any

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent

api = httpx.Client(
    base_url=os.environ.get("BACKEND_URL", "http://backend:8080"),
    headers={"X-Actor": "agent"},
    timeout=10,
)
log = logging.getLogger("APP.mcp")
mcp = MCPServer("APP", instructions="One sentence on what this app is.")

# --- infra marking: the contract with runner-ts/bridge.ts, keep as is -------------------------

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
        # the agent's mistake: say what was wrong and how to recover (see envs/todo)
        detail = body.get("detail", r.text) if isinstance(body, dict) else r.text
        raise ToolError(f"Error: {detail}")
    return body


# --- tools ---------------------------------------------------------------------------------

# @mcp.tool()
# @infra_guarded
# def list_items(...) -> str: ...

if __name__ == "__main__":
    mcp.run(
        transport="streamable-http",
        host="0.0.0.0",
        port=8000,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["localhost:*", "127.0.0.1:*", "mcp:*"],
            allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
        ),
    )
