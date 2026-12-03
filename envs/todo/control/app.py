"""The control door: only the orchestrator uses it, never the agent.

- GET  /health  : the database, backend and MCP server are all up (no token: reveals nothing)
- POST /reset   : put the world back to the seed and snapshot it (schema sims_seed), in one
                  transaction
- POST /verify  : run a task's verifier against the real database (read-only)

Verifiers are `verify(world) -> Verdict` and must return `world.check(...)` (src/sims/verify,
mounted at /srv/sims/verify): check() compares every table and column with the snapshot and
fails any change the task did not expect. A verifier that returns anything else is refused.

reset and verify need `Authorization: Bearer $SIMS_CONTROL_TOKEN`. The port is not routed
through nginx and is not reachable through the agent's tools.
"""

from __future__ import annotations

import hmac
import importlib.util
import os
import re
import tomllib
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.rows import dict_row
from pydantic import BaseModel

from sims.verify import World, has_snapshot, is_checked, take_snapshot

DATABASE_URL = os.environ["DATABASE_URL"]
TOKEN = os.environ["SIMS_CONTROL_TOKEN"]
TODAY = date.fromisoformat(os.environ.get("SIMS_TODAY", "2026-12-03"))
BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8080")
MCP_URL = os.environ.get("MCP_URL", "http://mcp:8000/mcp")
ENV_NAME = os.environ.get("SIMS_ENV_NAME", "todo")
TASKS_DIR = Path(os.environ.get("TASKS_DIR", "/tasks"))
SEED_SQL = Path(os.environ.get("SEED_SQL", "/db/seed.sql"))
# How this environment is compared with its seed: skipped tables/columns, the activity log.
VERIFY_CONFIG = Path(os.environ.get("VERIFY_CONFIG", "/env/verify.toml"))

TASK_ID = re.compile(r"^[a-z0-9_-]+/[a-z0-9_-]+$")

app = FastAPI(title=f"{ENV_NAME} control", version="1.0.0")


# HTTPBearer also gives the /docs page an "Authorize" button for the token.
bearer = HTTPBearer(auto_error=False)


def require_token(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    given = creds.credentials if creds else ""
    if not hmac.compare_digest(given.encode(), TOKEN.encode()):
        raise HTTPException(401, "missing or wrong control token")


class VerifyRequest(BaseModel):
    task: str  # e.g. "todo/001"


class Verdict(BaseModel):
    task: str
    passed: bool
    reasons: list[str]
    warnings: list[str] = []
    details: dict[str, Any] = {}


def _config() -> dict[str, Any]:
    # read on every call, like the verifiers, so an edit takes effect without a restart
    return tomllib.loads(VERIFY_CONFIG.read_text()) if VERIFY_CONFIG.is_file() else {}


@app.get("/health")
def health() -> dict[str, str]:
    status: dict[str, str] = {}
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=3) as conn:
            conn.execute("SELECT 1")
        status["db"] = "ok"
    except Exception as e:  # noqa: BLE001
        status["db"] = f"down: {e.__class__.__name__}"
    try:
        httpx.get(f"{BACKEND_URL}/health", timeout=3).raise_for_status()
        status["backend"] = "ok"
    except Exception as e:  # noqa: BLE001
        status["backend"] = f"down: {e.__class__.__name__}"
    try:
        # Any HTTP answer means the MCP server is listening; a GET without a session is refused.
        httpx.get(MCP_URL, timeout=3)
        status["mcp"] = "ok"
    except Exception as e:  # noqa: BLE001
        status["mcp"] = f"down: {e.__class__.__name__}"
    if any(v != "ok" for v in status.values()):
        raise HTTPException(503, status)
    return status


@app.post("/reset", dependencies=[Depends(require_token)])
def reset() -> dict[str, str]:
    skip_tables = _config().get("compare", {}).get("skip_tables", [])
    with psycopg.connect(DATABASE_URL) as conn:  # one transaction: commit on success
        # every table in the app's schema, so this service fits any environment unchanged
        tables = [
            r[0]
            for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ]
        conn.execute(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE")
        conn.execute(SEED_SQL.read_text())
        # the start state every verifier compares against
        try:
            take_snapshot(conn, skip_tables)
        except ValueError as e:
            raise HTTPException(500, f"cannot snapshot the seed: {e}") from e
    return {"status": "reset"}


def _load_verifier(task: str):
    if not TASK_ID.match(task) or not task.startswith(f"{ENV_NAME}/"):
        raise HTTPException(422, f"task must look like '{ENV_NAME}/<id>'")
    path = TASKS_DIR / task / "verifier.py"
    if not path.is_file():
        raise HTTPException(404, f"no verifier for task {task}")
    # Loaded fresh each call, so an edited verifier takes effect without a restart.
    spec = importlib.util.spec_from_file_location(f"verifier_{task.replace('/', '_')}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verify


@app.post("/verify", dependencies=[Depends(require_token)])
def verify(body: VerifyRequest) -> Verdict:
    verify_fn = _load_verifier(body.task)
    with psycopg.connect(DATABASE_URL, row_factory=dict_row) as conn:
        conn.read_only = True  # a verifier can look, never touch
        if not has_snapshot(conn):
            raise HTTPException(409, "no seed snapshot: call /reset first")
        result = verify_fn(World(conn, TODAY, _config()))
    if not is_checked(result):
        raise HTTPException(
            500,
            f"the verifier for {body.task} must return world.check(...), not {type(result).__name__}",
        )
    return Verdict(
        task=body.task,
        passed=result.passed,
        reasons=result.reasons,
        warnings=result.warnings,
        details=result.details,
    )
