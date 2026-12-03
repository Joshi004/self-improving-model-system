"""APP's agent door: MCP tools that call the backend API (never SQL).

Tool design rules (notes02 §9): mirror what a UI user can do; write descriptions like
documentation; errors say how to recover; 3-6 tools, sized sensibly.
See envs/todo/mcp/server.py for the full pattern (_call, ToolError, Annotated Field docs).
"""

import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

api = httpx.Client(
    base_url=os.environ.get("BACKEND_URL", "http://backend:8080"),
    headers={"X-Actor": "agent"},
    timeout=10,
)
mcp = MCPServer("APP", instructions="One sentence on what this app is.")

# @mcp.tool()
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
