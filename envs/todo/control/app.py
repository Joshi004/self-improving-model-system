"""The control door: only the orchestrator uses it, never the agent.

- GET  /health  : the database, backend and MCP server are all up (no token: reveals nothing)
- POST /reset   : load a world and snapshot it (schema sims_seed), in one transaction. The body
                  names the world, {"world": "w007"}; without one, w000. Worlds are files,
                  envs/<env>/worlds/wNNN.sql, mounted at /env/worlds
- POST /verify  : run a task's verifier against the real database (read-only)

The world's clock is its `sims_world` row (name, now): the backend reports it to the tools, and
/verify hands the loaded world's clock to the verifier.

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
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from sims.verify import World, has_snapshot, is_checked, take_snapshot
from sims.verify.world import SEED_SCHEMA

DATABASE_URL = os.environ["DATABASE_URL"]
TOKEN = os.environ["SIMS_CONTROL_TOKEN"]
BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8080")
MCP_URL = os.environ.get("MCP_URL", "http://mcp:8000/mcp")
ENV_NAME = os.environ.get("SIMS_ENV_NAME", "todo")
TASKS_DIR = Path(os.environ.get("TASKS_DIR", "/tasks"))
# The worlds a reset can load: wNNN.sql, each filling every table and sims_world.
WORLDS_DIR = Path(os.environ.get("WORLDS_DIR", "/env/worlds"))
DEFAULT_WORLD = "w000"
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


class ResetRequest(BaseModel):
    # the pattern keeps the name a plain file name: a bad one is refused with 422
    world: str = Field(DEFAULT_WORLD, pattern=r"^w[0-9]{3}$")


class ResetReply(BaseModel):
    status: str
    world: str
    now: datetime  # the world's local date and time, as in sims_world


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
def reset(body: ResetRequest | None = None) -> ResetReply:
    world = (body or ResetRequest()).world
    path = WORLDS_DIR / f"{world}.sql"
    if not path.is_file():
        raise HTTPException(
            404, f"no world {world}: {ENV_NAME}'s worlds/{world}.sql does not exist"
        )
    skip_tables = _config().get("compare", {}).get("skip_tables", [])
    # one transaction: commit on success, roll back on any error (an HTTPException included)
    with psycopg.connect(DATABASE_URL) as conn:
        # every table in the app's schema, so this service fits any environment unchanged
        tables = [
            r[0]
            for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ]
        conn.execute(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE")
        conn.execute(path.read_text())
        clocks = conn.execute("SELECT name, now FROM sims_world").fetchall()
        if [c[0] for c in clocks] != [world]:
            raise HTTPException(
                500, f"world file {world}.sql must set sims_world to {world}, not {clocks}"
            )
        # the start state every verifier compares against
        try:
            take_snapshot(conn, skip_tables)
        except ValueError as e:
            raise HTTPException(500, f"cannot snapshot world {world}: {e}") from e
    return ResetReply(status="reset", world=world, now=clocks[0][1])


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
        # the clock of the world as it was loaded, so the verifier and the tools agree on today
        clock = conn.execute(f"SELECT now FROM {SEED_SCHEMA}.sims_world").fetchone()
        if clock is None:
            raise HTTPException(500, "the loaded world has no clock (sims_world is empty)")
        result = verify_fn(World(conn, clock["now"], _config()))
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
