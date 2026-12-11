"""Stacks: running copies of an env, side by side, one attempt at a time on each (phase 3.1).

    uv run foundry stack up <env> -n N [--recreate]   <env>-s1 … <env>-sN, each its own Compose project
    uv run foundry stack ls [<env>]                    state, env code, busy or free, page and ports
    uv run foundry stack down <env>                    removes them and their volumes

`claim(env)` hands one pooled stack, locked, to a user that needs it for a while (`foundry gate`).

A stack is a Compose project of envs/<env>/compose.yaml: its own database, MCP server, control door
and networks. The env's own stack (`todo`, named by COMPOSE_PROJECT_NAME in envs/<env>/.env, on the
ports set there) is the one a person starts and watches, the gate tests use and a plain
`foundry run` uses; `stack up` and `stack down` never touch it.

A pooled stack (`<env>-sN`) is started by Foundry with:
  - every `<ENV>_*_PORT` empty: Docker picks a free host port, still on 127.0.0.1 (D3); Foundry reads
    the ports back from `docker compose ps`;
  - SIMS_IMAGE_TAG: the env hash, so the env's images are built once and shared by its stacks;
  - SIMS_ENV_HASH: the same hash, kept as the control container's `sims.env-hash` label. A stack whose
    label differs from the env code on disk is stale: `foundry run` refuses it.
The control token still comes from envs/<env>/.env, which compose reads itself.

Stacks are reused (D2): reset before each attempt loads the attempt's world afresh, the lock keeps
two attempts off one stack, and the runner is removed before verify (src/foundry/container.py).

The lock is a file per stack in .foundry/locks/, held with flock by the `foundry run` that uses the
stack, from its first health check to its label. The system frees it when the process ends, however
it ends, so a killed run never leaves a stack locked. A killed run can leave its runner container
behind, though: `remove_leftovers` removes it before the next attempt on that stack.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, Self

from foundry.container import project_name
from foundry.provenance import env_hash
from foundry.task import ROOT

LOCK_DIR = Path(".foundry") / "locks"
# `foundry run`'s exit code when its stack is busy: nothing was touched (a batch tells it from 1)
BUSY_EXIT = 4
HASH_LABEL = "sims.env-hash"
# each env service's port inside its container (envs/_template/compose.yaml), and its setting's name
SERVICE_PORTS = {"frontend": 80, "backend": 8080, "mcp": 8000, "control": 9000}
PORT_SETTINGS = {"frontend": "WEB", "backend": "API", "mcp": "MCP", "control": "CONTROL"}
STACK_NAME = re.compile(r"^(?P<env>[a-z0-9_]+)-s(?P<n>[1-9][0-9]*)$")


class StackError(RuntimeError):
    """A stack that cannot be used or changed as asked; nothing was touched."""


class StackBusy(StackError):
    """Another `foundry run` holds the stack."""


@dataclass(frozen=True)
class Stack:
    env: str
    # the Compose project: `todo-s2`, or the env's own (`todo`)
    project: str
    own: bool = False

    @property
    def name(self) -> str:
        return self.project

    @property
    def number(self) -> int | None:
        found = STACK_NAME.match(self.project)
        return None if self.own or not found else int(found["n"])


def stack_project(env: str, n: int) -> str:
    return f"{env}-s{n}"


def pool_stack(env: str, n: int) -> Stack:
    return Stack(env, stack_project(env, n))


def own_stack(env: str, root: Path = ROOT) -> Stack:
    return Stack(env, project_name(env, root), own=True)


def parse_stack(name: str, env: str) -> Stack:
    """`todo-s2` for env todo; anything else (another env's stack, the env's own name) is refused."""
    found = STACK_NAME.match(name)
    if not found:
        raise StackError(
            f"{name!r} is not a stack name: stacks are <env>-s<N>, for example {env}-s1"
        )
    if found["env"] != env:
        raise StackError(f"stack {name} belongs to env {found['env']}, the task to env {env}")
    return Stack(env, name)


def image_tag(hash_: str | None, env: str) -> str:
    if not hash_:
        raise StackError(f"cannot hash envs/{env}/ (git cannot list it)")
    return hash_.removeprefix("sha256:")[:12]


def stack_environ(
    env: str, hash_: str | None, environ: dict[str, str] | None = None
) -> dict[str, str]:
    """The environment `docker compose` gets for a pooled stack (module docstring).

    Shell values win over envs/<env>/.env in compose, so the empty ports here override the fixed ones there.
    """
    out = dict(os.environ if environ is None else environ)
    out["SIMS_IMAGE_TAG"] = image_tag(hash_, env)
    out["SIMS_ENV_HASH"] = hash_ or ""
    for setting in PORT_SETTINGS.values():
        out[f"{env.upper()}_{setting}_PORT"] = ""
    return out


def compose_command(stack: Stack, *args: str, root: Path = ROOT) -> list[str]:
    return [
        "docker",
        "compose",
        "-p",
        stack.project,
        "-f",
        str(root / "envs" / stack.env / "compose.yaml"),
        *args,
    ]


def _docker(
    command: list[str], *, env: dict[str, str] | None = None, capture: bool = True
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(command, capture_output=capture, text=True, check=False, env=env)
    except OSError as err:
        raise StackError(f"cannot run docker: {err}") from err


def _tail(proc: subprocess.CompletedProcess[str]) -> str:
    return ((proc.stderr or "") + (proc.stdout or "")).strip()[-400:] or f"exit {proc.returncode}"


# --- what is running ------------------------------------------------------------------------------


def projects() -> dict[str, str]:
    """Every Compose project Docker knows, running or not: name → status ("running(5)", "exited(5)")."""
    proc = _docker(["docker", "compose", "ls", "--all", "--format", "json"])
    if proc.returncode != 0:
        raise StackError(f"docker compose ls failed: {_tail(proc)}")
    listed = json.loads(proc.stdout or "[]")
    return {p["Name"]: p.get("Status", "") for p in listed if isinstance(p, dict) and "Name" in p}


def pool_stacks(env: str, known: dict[str, str]) -> list[Stack]:
    """The env's pooled stacks among `known` projects, by number."""
    found = [
        (int(m["n"]), name) for name in known if (m := STACK_NAME.match(name)) and m["env"] == env
    ]
    return [Stack(env, name) for _n, name in sorted(found)]


def parse_ps(text: str) -> list[dict[str, Any]]:
    """`docker compose ps --format json`: one object per line (Compose 2.21+) or one array (before)."""
    text = text.strip()
    if not text:
        return []
    if text.startswith("["):
        return [c for c in json.loads(text) if isinstance(c, dict)]
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def ports_from_ps(containers: list[dict[str, Any]]) -> dict[str, int]:
    """service → its published host port, for the env's services (SERVICE_PORTS)."""
    ports: dict[str, int] = {}
    for c in containers:
        service = c.get("Service")
        want = SERVICE_PORTS.get(service or "")
        for pub in c.get("Publishers") or []:
            if pub.get("TargetPort") == want and pub.get("PublishedPort"):
                ports[service] = int(pub["PublishedPort"])
    return ports


def published_ports(stack: Stack, root: Path = ROOT) -> dict[str, int]:
    proc = _docker(compose_command(stack, "ps", "--format", "json", root=root))
    if proc.returncode != 0:
        raise StackError(f"docker compose ps of {stack.name} failed: {_tail(proc)}")
    return ports_from_ps(parse_ps(proc.stdout))


def running_env_hash(stack: Stack) -> str | None:
    """The env hash the stack's control container was started with: "" when it has none (started by
    hand), None when the stack has no running control container."""
    proc = _docker(
        [
            "docker",
            "ps",
            "--filter",
            f"label=com.docker.compose.project={stack.project}",
            "--filter",
            "label=com.docker.compose.service=control",
            "--format",
            '{{.Label "' + HASH_LABEL + '"}}',
        ]
    )
    if proc.returncode != 0:
        raise StackError(f"docker ps failed: {_tail(proc)}")
    lines = proc.stdout.splitlines()
    return lines[0].strip() if lines else None


def check_env_code(
    stack: Stack, root: Path = ROOT, say: Callable[[str], None] = print
) -> str | None:
    """The env hash the stack runs, for the log; refuses a pooled stack that is down or stale.

    The env's own stack is only warned about, and only when it carries a hash that differs: started
    by hand, it carries none, and then nothing is known (it was never checked before 3.1).
    """
    want = env_hash(stack.env, root)
    try:
        have = running_env_hash(stack)
    except StackError:
        if stack.own:
            return None
        raise
    if stack.own:
        if have and want and have != want:
            say(
                f"! the {stack.name} stack was started from other code than envs/{stack.env}/ on disk: "
                # down -v: Postgres loads the schema and the seed only into an empty volume
                f"restart it (cd envs/{stack.env} && docker compose down -v && docker compose up -d --build)"
            )
        return have or None
    restart = f"uv run foundry stack up {stack.env} -n {stack.number}"
    if have is None:
        raise StackError(f"stack {stack.name} is not running (start it: {restart})")
    if have != want:
        raise StackError(
            f"stack {stack.name} runs other code than envs/{stack.env}/ on disk (restart it: {restart})"
        )
    return have


def remove_leftovers(stack: Stack) -> list[str]:
    """Removes runner and model-proxy containers left on the stack by a run that was killed.

    They are the project's one-off containers (`docker compose run`). Call it with the lock held.
    """
    proc = _docker(
        [
            "docker",
            "ps",
            "-a",
            "--filter",
            f"label=com.docker.compose.project={stack.project}",
            "--filter",
            "label=com.docker.compose.oneoff=True",
            "--format",
            "{{.Names}}",
        ]
    )
    if proc.returncode != 0:
        raise StackError(f"docker ps failed: {_tail(proc)}")
    names = [n.strip() for n in proc.stdout.splitlines() if n.strip()]
    for name in names:
        removed = _docker(["docker", "rm", "-f", name])
        if removed.returncode != 0:
            raise StackError(f"cannot remove {name}, left on {stack.name}: {_tail(removed)}")
    return names


# --- the lock -------------------------------------------------------------------------------------


class StackLock:
    """One `foundry run` per stack: flock on .foundry/locks/<project>.lock (module docstring)."""

    def __init__(self, stack: Stack, root: Path = ROOT) -> None:
        self.stack = stack
        self.path = root / LOCK_DIR / f"{stack.project}.lock"
        self._file: IO[str] | None = None

    def acquire(self) -> Self:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        file = self.path.open("a+")
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.close()
            raise StackBusy(
                f"stack {self.stack.name} is busy: another foundry run is using it"
            ) from None
        file.seek(0)
        file.truncate()
        file.write(f"{os.getpid()}\n")
        file.flush()
        self._file = file
        return self

    def release(self) -> None:
        if self._file is not None:
            fcntl.flock(self._file, fcntl.LOCK_UN)
            self._file.close()
            self._file = None

    def __enter__(self) -> Self:
        return self.acquire()

    def __exit__(self, *_exc: object) -> None:
        self.release()


def is_busy(stack: Stack, root: Path = ROOT) -> bool:
    try:
        StackLock(stack, root).acquire().release()
    except StackBusy:
        return True
    return False


# --- the commands ---------------------------------------------------------------------------------


def page_url(ports: dict[str, int]) -> str:
    return f"http://127.0.0.1:{ports['frontend']}" if "frontend" in ports else "-"


def build_images(
    env: str, *, root: Path = ROOT, say: Callable[[str], None] = print
) -> dict[str, str]:
    """Builds the env's images for the code on disk, tagged with its hash (cached when nothing changed);
    the compose environment its pooled stacks start with."""
    if not (root / "envs" / env / "compose.yaml").is_file():
        raise StackError(f"no envs/{env}/compose.yaml")
    if not (root / "envs" / env / ".env").is_file():
        raise StackError(f"envs/{env}/.env: not found (copy .env.example and set the token)")
    hash_ = env_hash(env, root)
    environ = stack_environ(env, hash_)
    tag = image_tag(hash_, env)
    say(f"building {env}'s images, tag {tag} (cached when nothing changed)")
    started = time.monotonic()
    built = _docker(
        compose_command(pool_stack(env, 1), "build", root=root), env=environ, capture=False
    )
    if built.returncode != 0:
        raise StackError(f"the {env} images did not build (exit {built.returncode})")
    say(f"images ready in {time.monotonic() - started:.1f} s")
    return environ


def start(
    stack: Stack,
    environ: dict[str, str],
    *,
    exists: bool,
    why: str = "stopped or stale",
    root: Path = ROOT,
    say: Callable[[str], None] = print,
) -> None:
    """(Re)starts a pooled stack from images build_images made; the caller holds its lock. An existing
    stack is removed with its volumes first: Postgres loads the schema only into an empty volume."""
    if exists:
        say(f"{stack.name}: removing ({why})")
        down = _docker(
            compose_command(stack, "down", "-v", "--remove-orphans", root=root), env=environ
        )
        if down.returncode != 0:
            raise StackError(f"{stack.name}: docker compose down failed: {_tail(down)}")
    started = time.monotonic()
    proc = _docker(
        compose_command(stack, "up", "-d", "--no-build", "--wait", root=root), env=environ
    )
    if proc.returncode != 0:
        raise StackError(f"{stack.name}: docker compose up failed: {_tail(proc)}")
    took = time.monotonic() - started
    say(f"{stack.name}: started in {took:.1f} s, page {page_url(published_ports(stack, root))}")


def up(
    env: str,
    n: int,
    *,
    recreate: bool = False,
    root: Path = ROOT,
    say: Callable[[str], None] = print,
) -> None:
    """Starts `<env>-s1` … `<env>-sN` on the env code on disk; current ones are left as they are."""
    if n < 1:
        raise StackError("-n must be 1 or more")
    environ = build_images(env, root=root, say=say)
    hash_ = environ["SIMS_ENV_HASH"]
    known = projects()
    for i in range(1, n + 1):
        stack = pool_stack(env, i)
        exists = stack.project in known
        if exists and not recreate and running_env_hash(stack) == hash_:
            say(f"{stack.name}: running, current: left as it is")
            continue
        with StackLock(stack, root):
            why = "--recreate" if recreate else "stopped or stale"
            start(stack, environ, exists=exists, why=why, root=root, say=say)


def claim(
    env: str, *, root: Path = ROOT, say: Callable[[str], None] = print
) -> tuple[Stack, StackLock]:
    """A pooled stack of the env for one user that needs it for a while (`foundry gate`), its lock
    held: the first free one that runs the code on disk; else the first free stale or stopped one,
    restarted; else the next number, started. Leftover runner containers are removed. The caller
    releases the lock."""
    known = projects()
    want = env_hash(env, root)
    pool = pool_stacks(env, known)

    def take(stack: Stack) -> StackLock | None:
        try:
            return StackLock(stack, root).acquire()
        except StackBusy:
            return None

    chosen: tuple[Stack, StackLock] | None = None
    for stack in pool:
        lock = take(stack)
        if lock is None:
            continue
        if want and running_env_hash(stack) == want:
            chosen = (stack, lock)
            break
        lock.release()
    if chosen is None:
        for stack in pool:
            lock = take(stack)
            if lock is None:
                continue
            try:
                start(stack, build_images(env, root=root, say=say), exists=True, root=root, say=say)
            except BaseException:
                lock.release()
                raise
            chosen = (stack, lock)
            break
    if chosen is None:
        number = max((s.number or 0 for s in pool), default=0) + 1
        stack = pool_stack(env, number)
        lock = StackLock(stack, root).acquire()
        try:
            start(
                stack,
                build_images(env, root=root, say=say),
                exists=stack.project in known,
                root=root,
                say=say,
            )
        except BaseException:
            lock.release()
            raise
        chosen = (stack, lock)
    stack, lock = chosen
    try:
        check_env_code(stack, root, say)
        remove_leftovers(stack)
    except BaseException:
        lock.release()
        raise
    return stack, lock


def down(env: str, *, root: Path = ROOT, say: Callable[[str], None] = print) -> bool:
    """Removes every `<env>-sN` and its volumes, skipping busy ones; True when all were removed."""
    stacks = pool_stacks(env, projects())
    if not stacks:
        say(f"no {env} stacks")
        return True
    environ = stack_environ(env, env_hash(env, root) or "sha256:unknown")
    done = True
    for stack in stacks:
        try:
            with StackLock(stack, root):
                proc = _docker(
                    compose_command(stack, "down", "-v", "--remove-orphans", root=root), env=environ
                )
        except StackBusy as err:
            say(f"{stack.name}: skipped, {err}")
            done = False
            continue
        if proc.returncode != 0:
            say(f"{stack.name}: docker compose down failed: {_tail(proc)}")
            done = False
        else:
            say(f"{stack.name}: removed")
    return done


@dataclass(frozen=True)
class StackInfo:
    stack: Stack
    status: str
    code: str  # current, stale, unknown
    busy: bool
    ports: dict[str, int]


def describe(env: str | None = None, root: Path = ROOT) -> list[StackInfo]:
    """The env's own stack and its pooled ones (every env's when `env` is None), as Docker has them."""
    known = projects()
    envs = (
        [env]
        if env
        else sorted(
            p.name for p in (root / "envs").iterdir() if p.is_dir() and not p.name.startswith("_")
        )
    )
    out: list[StackInfo] = []
    for name in envs:
        want = env_hash(name, root)
        candidates = []
        own = own_stack(name, root) if (root / "envs" / name / ".env").is_file() else None
        if own and own.project in known:
            candidates.append(own)
        candidates += pool_stacks(name, known)
        for stack in candidates:
            have = running_env_hash(stack)
            code = "unknown" if not have else ("current" if have == want else "stale")
            out.append(
                StackInfo(
                    stack,
                    known.get(stack.project, ""),
                    code,
                    is_busy(stack, root),
                    published_ports(stack, root),
                )
            )
    return out


def render(infos: list[StackInfo]) -> str:
    if not infos:
        return "no stacks running (start some: uv run foundry stack up <env> -n N)\n"
    rows = [("stack", "state", "env code", "busy", "page", "control", "api", "mcp")]
    for i in infos:
        rows.append(
            (
                i.stack.name + (" (own)" if i.stack.own else ""),
                i.status,
                i.code,
                "busy" if i.busy else "free",
                page_url(i.ports),
                *(str(i.ports.get(s, "-")) for s in ("control", "backend", "mcp")),
            )
        )
    widths = [max(len(r[c]) for r in rows) for c in range(len(rows[0]))]
    return "".join(
        "  ".join(v.ljust(w) for v, w in zip(r, widths, strict=True)).rstrip() + "\n" for r in rows
    )
