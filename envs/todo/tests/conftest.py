"""Tests run against a running stack: `docker compose up -d --build` in envs/todo first.
After a change to db/schema.sql or worlds/w000.sql, `docker compose down -v` before it: Postgres
loads them only into an empty volume, so a running stack keeps the old schema.

Each test starts from a freshly reset world (through the control door): w000, unless it resets to
another one itself.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values

ENV_DIR = Path(__file__).resolve().parents[1]
WORLDS = sorted(p.stem for p in (ENV_DIR / "worlds").glob("w[0-9][0-9][0-9].sql"))
CONFIG = {
    **dotenv_values(ENV_DIR / ".env.example"),
    **dotenv_values(ENV_DIR / ".env"),
    **os.environ,
}

API_URL = f"http://localhost:{CONFIG['TODO_API_PORT']}"
MCP_URL = f"http://localhost:{CONFIG['TODO_MCP_PORT']}/mcp"
CONTROL_URL = f"http://localhost:{CONFIG['TODO_CONTROL_PORT']}"
TOKEN = CONFIG["SIMS_CONTROL_TOKEN"]


@pytest.fixture
def control() -> Iterator[httpx.Client]:
    with httpx.Client(
        base_url=CONTROL_URL, headers={"Authorization": f"Bearer {TOKEN}"}, timeout=10
    ) as client:
        yield client


@pytest.fixture
def api(control: httpx.Client) -> Iterator[httpx.Client]:
    control.post("/reset").raise_for_status()
    with httpx.Client(base_url=API_URL, timeout=10) as client:
        yield client
