"""An env's doors, as Foundry control uses them: health, reset, verify, and the world's clock.

    control door  (envs/<env>/control/app.py)   GET /health, POST /reset {"world"}, POST /verify
    the app's API (envs/<env>/backend)           GET /meta/today: the loaded world's date, time and name;
                                                 any route, for a task's hand gates (src/foundry/gates.py)
    the MCP door                                 only its URL: the runner, and the gate's solutions
                                                 (src/foundry/toolbox.py), are the ones that talk to it

A runner on the host reaches MCP at its host port; one in a container reaches it on the env's agent
network at AGENT_MCP_URL: every env names its MCP service `mcp` and serves it on 8000 at /mcp
(envs/_template/compose.yaml), and its server allows the Host `mcp:8000`.

For the env's own stack the ports and the control token come from envs/<env>/.env (`<ENV>_CONTROL_PORT`,
`<ENV>_API_PORT`, `<ENV>_MCP_PORT`, `SIMS_CONTROL_TOKEN`; see envs/_template/.env.example). A pooled stack
(`todo-s2`, src/foundry/stacks.py) has ports Docker picked, read back from Docker, and the same token. The token is sent on reset
and verify only, and never leaves control: the runner gets the MCP URL, nothing else from here.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

from foundry.task import ROOT

TIMEOUT_S = 10.0
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_DATE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
# A world's name: envs/<env>/worlds/<name>.sql
WORLD = re.compile(r"^w[0-9]{3}$")
DEFAULT_WORLD = "w000"
AGENT_MCP_URL = "http://mcp:8000/mcp"


class ControlError(RuntimeError):
    """A door that did not answer as it should: the attempt is INFRA."""


def world_names(env: str, root: Path = ROOT) -> list[str]:
    """The env's worlds, sorted: every envs/<env>/worlds/wNNN.sql."""
    folder = root / "envs" / env / "worlds"
    return sorted(f.stem for f in folder.glob("w*.sql") if WORLD.match(f.stem) and f.is_file())


@dataclass(frozen=True)
class Health:
    ok: bool
    # per service, e.g. {"db": "ok", "backend": "down: ConnectError", "mcp": "ok"}; None when unreachable
    services: dict[str, str] | None
    error: str | None = None

    def as_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"ok": self.ok, "services": self.services}
        if self.error is not None:
            out["error"] = self.error
        return out


@dataclass(frozen=True)
class WorldClock:
    """The loaded world's clock, as the env's tools report it (GET /meta/today)."""

    today: str  # YYYY-MM-DD
    time: str  # HH:MM:SS, the world's local time of day
    world: str  # wNNN

    @property
    def now(self) -> str:
        return f"{self.today}T{self.time}"


def describe_health(health: Health) -> str:
    down = [f"{name} {state}" for name, state in (health.services or {}).items() if state != "ok"]
    return ", ".join(down) if down else (health.error or "unknown")


@dataclass
class EnvDoors:
    env: str
    control_url: str
    api_url: str
    mcp_url: str
    token: str = field(repr=False)
    transport: httpx.BaseTransport | None = field(default=None, repr=False)
    agent_mcp_url: str = AGENT_MCP_URL

    @classmethod
    def from_env(cls, env: str, root: Path = ROOT) -> EnvDoors:
        """The env's own stack: ports and token from envs/<env>/.env; a missing file or key is a
        ControlError naming it."""
        need = _env_file(env, root)
        prefix = env.upper()
        return cls(
            env=env,
            control_url=f"http://localhost:{need(f'{prefix}_CONTROL_PORT')}",
            api_url=f"http://localhost:{need(f'{prefix}_API_PORT')}",
            mcp_url=f"http://localhost:{need(f'{prefix}_MCP_PORT')}/mcp",
            token=need("SIMS_CONTROL_TOKEN"),
        )

    @classmethod
    def for_stack(
        cls, env: str, stack: str, ports: Mapping[str, int], root: Path = ROOT
    ) -> EnvDoors:
        """A pooled stack (src/foundry/stacks.py): the ports Docker picked for it, read back by
        service; the token is the env's own, from envs/<env>/.env."""
        need = _env_file(env, root)
        missing = [s for s in ("control", "backend", "mcp") if s not in ports]
        if missing:
            raise ControlError(
                f"stack {stack} publishes no port for {', '.join(missing)} (is it running?)"
            )
        return cls(
            env=env,
            control_url=f"http://127.0.0.1:{ports['control']}",
            api_url=f"http://127.0.0.1:{ports['backend']}",
            mcp_url=f"http://127.0.0.1:{ports['mcp']}/mcp",
            token=need("SIMS_CONTROL_TOKEN"),
        )

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=TIMEOUT_S, transport=self.transport)

    def health(self) -> Health:
        """Never raises: an unhealthy or unreachable env is an answer, not an error."""
        try:
            with self._client() as client:
                response = client.get(f"{self.control_url}/health")
        except httpx.HTTPError as err:
            return Health(ok=False, services=None, error=_error_text(err))
        try:
            body = response.json()
        except ValueError:
            body = None
        if response.is_success:
            return Health(ok=True, services=body if isinstance(body, dict) else None)
        # FastAPI puts the 503's per-service status under `detail`
        detail = body.get("detail") if isinstance(body, dict) else None
        return Health(
            ok=False,
            services=detail if isinstance(detail, dict) else None,
            error=f"HTTP {response.status_code}",
        )

    def reset(self, world: str = DEFAULT_WORLD) -> dict[str, Any]:
        """Load `world` and snapshot it; the reply names the world loaded and its `now`."""
        reply = self._post("/reset", {"world": world})
        loaded = reply.get("world") if isinstance(reply, dict) else None
        if loaded != world:
            raise ControlError(f"/reset: asked for world {world}, got {str(reply)[:200]}")
        return reply

    def verify(self, task_id: str) -> dict[str, Any]:
        verdict = self._post("/verify", {"task": task_id})
        if not isinstance(verdict, dict) or not isinstance(verdict.get("passed"), bool):
            raise ControlError(f"/verify: not a verdict: {str(verdict)[:200]}")
        return verdict

    def backend(self, method: str, path: str, body: Any = None) -> httpx.Response:
        """One call to the app's API, as a person on the page makes it (no token). The answer is
        returned whatever its status; only a door that doesn't answer is a ControlError."""
        try:
            with self._client() as client:
                return client.request(method, f"{self.api_url}{path}", json=body)
        except httpx.HTTPError as err:
            raise ControlError(f"{method} {path}: {_error_text(err)}") from err

    def world_clock(self) -> WorldClock:
        """The world's date and time as the env's tools report them, so the stamp, the tools and
        the verifier agree; and the world's name, so an attempt knows which world it ran on."""
        url = f"{self.api_url}/meta/today"
        try:
            with self._client() as client:
                response = client.get(url)
        except httpx.HTTPError as err:
            raise ControlError(f"{url}: {_error_text(err)}") from err
        if not response.is_success:
            raise ControlError(f"{url}: HTTP {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            body = None
        body = body if isinstance(body, dict) else {}
        today, now, world = body.get("today"), body.get("now"), body.get("world")
        if not (
            isinstance(today, str)
            and ISO_DATE.match(today)
            and _is_date(today)
            and isinstance(now, str)
            and ISO_DATE_TIME.match(now)
            and _is_date_time(now)
            and now[:10] == today
            and isinstance(world, str)
            and WORLD.match(world)
        ):
            raise ControlError(
                f'{url}: expected {{"today": "YYYY-MM-DD", "now": "YYYY-MM-DDTHH:MM:SS", '
                f'"world": "wNNN"}} that agree, got {str(body)[:200]}'
            )
        return WorldClock(today=today, time=now[11:], world=world)

    def _post(self, path: str, body: Any = None) -> Any:
        try:
            with self._client() as client:
                response = client.post(
                    f"{self.control_url}{path}",
                    headers={"Authorization": f"Bearer {self.token}"},
                    json=body,
                )
        except httpx.HTTPError as err:
            raise ControlError(f"{path}: {_error_text(err)}") from err
        if not response.is_success:
            raise ControlError(f"{path}: HTTP {response.status_code} {response.text[:500]}")
        try:
            return response.json()
        except ValueError as err:
            raise ControlError(f"{path}: the answer is not JSON") from err


def _env_file(env: str, root: Path) -> Callable[[str], str]:
    """Reads envs/<env>/.env; the returned function gives a key's value or a ControlError naming it."""
    file = root / "envs" / env / ".env"
    if not file.is_file():
        raise ControlError(f"envs/{env}/.env: not found (copy .env.example and set the token)")
    values = dotenv_values(file)

    def need(key: str) -> str:
        value = (values.get(key) or "").strip()
        if not value:
            raise ControlError(f"envs/{env}/.env: {key} is not set")
        return value

    return need


def _is_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _is_date_time(text: str) -> bool:
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def _error_text(err: Exception) -> str:
    message = str(err)
    return f"{type(err).__name__}: {message}" if message else type(err).__name__
