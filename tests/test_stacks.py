"""Stacks (src/foundry/stacks.py, phase 3.1): names, the compose environment, ports read back, the
env-code check, leftovers, the lock, and `foundry run --stack` refusing a busy or stale stack; and
`foundry reset` (3.4c), which takes the same lock and makes the same checks.

No Docker: its answers are recorded samples or fakes. The real check (four stacks, four runs at once)
is done by hand, as docs/implementation/phase-3.md §3.1 says.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from foundry import stacks
from foundry.cli import main
from foundry.control import EnvDoors
from foundry.stacks import Stack, StackBusy, StackError, StackLock
from foundry.task import ROOT

# `docker compose ps --format json` of a stack, as Compose 2.35 prints it (one object per line), cut down
PS = "\n".join(
    json.dumps(c)
    for c in [
        {
            "Service": "backend",
            "State": "running",
            "Publishers": [
                {"URL": "127.0.0.1", "TargetPort": 8080, "PublishedPort": 55001, "Protocol": "tcp"}
            ],
        },
        {
            "Service": "control",
            "State": "running",
            "Publishers": [
                {"URL": "127.0.0.1", "TargetPort": 9000, "PublishedPort": 55002, "Protocol": "tcp"}
            ],
        },
        {
            "Service": "mcp",
            "State": "running",
            "Publishers": [
                {"URL": "127.0.0.1", "TargetPort": 8000, "PublishedPort": 55003, "Protocol": "tcp"}
            ],
        },
        {
            "Service": "frontend",
            "State": "running",
            "Publishers": [
                {"URL": "127.0.0.1", "TargetPort": 80, "PublishedPort": 55004, "Protocol": "tcp"}
            ],
        },
        {"Service": "db", "State": "running", "Publishers": []},
    ]
)


@pytest.fixture
def locks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Lock files under tmp_path, not SIMS/.foundry (an absolute LOCK_DIR wins over any root)."""
    folder = tmp_path / "locks"
    monkeypatch.setattr(stacks, "LOCK_DIR", folder)
    return folder


# --- names ----------------------------------------------------------------------------------------


def test_a_stack_is_named_after_its_env_and_number() -> None:
    assert stacks.stack_project("todo", 3) == "todo-s3"
    stack = stacks.parse_stack("todo-s12", "todo")
    assert (stack.env, stack.project, stack.own, stack.number) == ("todo", "todo-s12", False, 12)


@pytest.mark.parametrize(
    ("name", "why"),
    [
        ("todo", "not a stack name"),
        ("todo-s0", "not a stack name"),
        ("todo-sx", "not a stack name"),
        ("todo-s1-x", "not a stack name"),
        ("calendar-s1", "belongs to env calendar"),
    ],
)
def test_other_names_are_refused(name: str, why: str) -> None:
    with pytest.raises(StackError, match=why):
        stacks.parse_stack(name, "todo")


def test_the_envs_own_stack_is_its_compose_project() -> None:
    own = stacks.own_stack("todo")
    assert own.own and own.number is None and own.env == "todo"


def test_pool_stacks_are_picked_out_by_env_and_sorted_by_number() -> None:
    known = {"todo-s10": "", "todo-s2": "", "todo": "", "calendar-s1": "", "other": ""}
    assert [s.project for s in stacks.pool_stacks("todo", known)] == ["todo-s2", "todo-s10"]


# --- the compose environment ------------------------------------------------------------------------


def test_a_pooled_stack_gets_empty_ports_and_its_env_hash() -> None:
    shell = {"PATH": "/usr/bin", "TODO_WEB_PORT": "3100"}
    env = stacks.stack_environ("todo", "sha256:" + "ab" * 32, shell)
    for setting in ("WEB", "API", "MCP", "CONTROL"):
        assert env[f"TODO_{setting}_PORT"] == ""
    assert env["SIMS_IMAGE_TAG"] == "ab" * 6
    assert env["SIMS_ENV_HASH"] == "sha256:" + "ab" * 32
    assert env["PATH"] == "/usr/bin"
    assert "SIMS_CONTROL_TOKEN" not in env, "compose reads the token from envs/<env>/.env itself"


def test_no_env_hash_no_stack() -> None:
    with pytest.raises(StackError, match="cannot hash envs/todo/"):
        stacks.stack_environ("todo", None, {})


def test_the_env_hash_covers_the_verifier_library(tmp_path: Path) -> None:
    """Control imports src/sims/verify once at start: a library change must make running stacks stale."""
    from foundry.provenance import env_hash

    files = {
        "envs/todo/compose.yaml": "services: {}",
        "envs/other/compose.yaml": "services: {}",
        "src/sims/verify/world.py": "one",
        "src/foundry/cli.py": "not env code",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    before = env_hash("todo", tmp_path)
    assert before and before == env_hash("todo", tmp_path)
    (tmp_path / "src/foundry/cli.py").write_text("changed")
    assert env_hash("todo", tmp_path) == before, "code no container runs changes nothing"
    (tmp_path / "envs/other/compose.yaml").write_text("changed")
    assert env_hash("todo", tmp_path) == before, "another env changes nothing"
    (tmp_path / "src/sims/verify/world.py").write_text("two")
    assert env_hash("todo", tmp_path) != before
    assert env_hash("missing", tmp_path) is None, "no env folder, no hash, whatever the library"


def test_the_verdict_hash_covers_only_what_can_change_a_verdict(tmp_path: Path) -> None:
    """A task's worlds.json (3.4d) goes stale with the worlds, the tools, the backend or control; not with
    the page, the tests, or the generator's code and word lists."""
    from foundry.provenance import verdict_hash

    files = {
        "envs/todo/worlds/w000.sql": "w000",
        "envs/todo/worlds/w001.sql": "w001",
        "envs/todo/worlds/generate.py": "rules",
        "envs/todo/worlds/words/home.txt": "words",
        "envs/todo/db/schema.sql": "schema",
        "envs/todo/backend/app.py": "backend",
        "envs/todo/mcp/server.py": "mcp",
        "envs/todo/control/app.py": "control",
        "envs/todo/verify.toml": "skips",
        "envs/todo/frontend/index.html": "page",
        "envs/todo/tests/test_x.py": "tests",
        "envs/todo/README.md": "readme",
        "envs/empty/db/schema.sql": "no worlds",
    }
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    before = verdict_hash("todo", tmp_path)
    assert before and before == verdict_hash("todo", tmp_path)
    for unchanged in (
        "envs/todo/worlds/generate.py",
        "envs/todo/worlds/words/home.txt",
        "envs/todo/frontend/index.html",
        "envs/todo/tests/test_x.py",
        "envs/todo/README.md",
    ):
        (tmp_path / unchanged).write_text("edited")
        assert verdict_hash("todo", tmp_path) == before, unchanged
    for changed in (
        "envs/todo/worlds/w001.sql",
        "envs/todo/db/schema.sql",
        "envs/todo/backend/app.py",
        "envs/todo/mcp/server.py",
        "envs/todo/control/app.py",
        "envs/todo/verify.toml",
    ):
        (tmp_path / changed).write_text("edited")
        after = verdict_hash("todo", tmp_path)
        assert after != before, changed
        before = after
    (tmp_path / "envs/todo/worlds/w002.sql").write_text("a new world")
    assert verdict_hash("todo", tmp_path) != before
    assert verdict_hash("empty", tmp_path) is None, "no world file, no hash"


def test_the_compose_command_names_the_project_and_the_envs_file() -> None:
    command = stacks.compose_command(Stack("todo", "todo-s2"), "up", "-d")
    assert command == [
        "docker",
        "compose",
        "-p",
        "todo-s2",
        "-f",
        str(ROOT / "envs/todo/compose.yaml"),
        "up",
        "-d",
    ]


# --- ports read back --------------------------------------------------------------------------------


def test_ports_are_read_back_per_service() -> None:
    ports = stacks.ports_from_ps(stacks.parse_ps(PS))
    assert ports == {"backend": 55001, "control": 55002, "mcp": 55003, "frontend": 55004}
    assert stacks.page_url(ports) == "http://127.0.0.1:55004"


def test_the_older_array_form_of_compose_ps_is_read_too() -> None:
    array = json.dumps([json.loads(line) for line in PS.splitlines()])
    assert stacks.parse_ps(array) == stacks.parse_ps(PS)
    assert stacks.parse_ps("") == []


# --- the env-code check -----------------------------------------------------------------------------


def fake_hashes(
    monkeypatch: pytest.MonkeyPatch, *, on_disk: str | None, running: str | None
) -> None:
    monkeypatch.setattr(stacks, "env_hash", lambda _env, _root=ROOT: on_disk)
    monkeypatch.setattr(stacks, "running_env_hash", lambda _stack: running)


def test_a_current_stack_passes_and_its_hash_is_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:new")
    assert stacks.check_env_code(Stack("todo", "todo-s2")) == "sha256:new"


def test_a_stale_stack_is_refused_with_the_command_that_restarts_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:old")
    with pytest.raises(StackError, match=r"uv run foundry stack up todo -n 2\)"):
        stacks.check_env_code(Stack("todo", "todo-s2"))


def test_a_stack_that_is_not_running_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_hashes(monkeypatch, on_disk="sha256:new", running=None)
    with pytest.raises(StackError, match="todo-s3 is not running"):
        stacks.check_env_code(Stack("todo", "todo-s3"))


def test_the_envs_own_stack_is_only_warned_about(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []
    own = Stack("todo", "todo", own=True)
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:old")
    assert stacks.check_env_code(own, say=said.append) == "sha256:old"
    assert len(said) == 1 and "started from other code" in said[0]
    # started by hand: no hash, nothing known, nothing said
    said.clear()
    fake_hashes(monkeypatch, on_disk="sha256:new", running="")
    assert stacks.check_env_code(own, say=said.append) is None
    assert said == []


# --- leftovers --------------------------------------------------------------------------------------


def test_leftover_runner_containers_are_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def docker(command: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        out = "foundry-runner-a\nfoundry-proxy-a\n" if command[1] == "ps" else ""
        return subprocess.CompletedProcess(command, 0, out, "")

    monkeypatch.setattr(stacks, "_docker", docker)
    assert stacks.remove_leftovers(Stack("todo", "todo-s1")) == [
        "foundry-runner-a",
        "foundry-proxy-a",
    ]
    assert "label=com.docker.compose.project=todo-s1" in calls[0]
    assert "label=com.docker.compose.oneoff=True" in calls[0]
    assert calls[1:] == [
        ["docker", "rm", "-f", "foundry-runner-a"],
        ["docker", "rm", "-f", "foundry-proxy-a"],
    ]


# --- the lock ---------------------------------------------------------------------------------------


def test_a_second_lock_on_one_stack_is_refused_and_others_are_free(locks: Path) -> None:
    s1, s2 = Stack("todo", "todo-s1"), Stack("todo", "todo-s2")
    with StackLock(s1):
        with pytest.raises(StackBusy, match="todo-s1 is busy"):
            StackLock(s1).acquire()
        assert stacks.is_busy(s1)
        with StackLock(s2):
            pass
    assert not stacks.is_busy(s1)
    assert (locks / "todo-s1.lock").is_file()


# a process that takes todo-s1's lock in the folder it is given, says so, and waits to be killed
HOLDER = """
import sys, time
from pathlib import Path
from foundry import stacks
stacks.LOCK_DIR = Path(sys.argv[1])
held = stacks.StackLock(stacks.Stack("todo", "todo-s1")).acquire()
print("held", flush=True)
time.sleep(60)
"""


def test_a_killed_holder_frees_the_lock(locks: Path) -> None:
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            HOLDER,
            str(locks),
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert holder.stdout is not None and holder.stdout.readline().strip() == "held"
        assert stacks.is_busy(Stack("todo", "todo-s1"))
        os.kill(holder.pid, signal.SIGKILL)
        holder.wait(timeout=10)
        deadline = time.monotonic() + 5
        while stacks.is_busy(Stack("todo", "todo-s1")) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert not stacks.is_busy(Stack("todo", "todo-s1"))
    finally:
        holder.kill()


# --- claim: a stack for the gate --------------------------------------------------------------------


def fake_pool(
    monkeypatch: pytest.MonkeyPatch, running: dict[str, str | None]
) -> list[tuple[str, str]]:
    """Pooled stacks named in `running` exist; their control runs that hash (None: stopped). Starting
    and building are recorded, not done."""
    done: list[tuple[str, str]] = []
    monkeypatch.setattr(stacks, "projects", lambda: dict.fromkeys(running, "running(5)"))
    monkeypatch.setattr(stacks, "env_hash", lambda _env, _root=ROOT: "sha256:new")
    monkeypatch.setattr(stacks, "running_env_hash", lambda stack: running.get(stack.project))
    monkeypatch.setattr(
        stacks, "build_images", lambda env, **_kw: done.append(("build", env)) or {"E": "1"}
    )

    def start(stack: Stack, environ: dict[str, str], *, exists: bool, **_kw: Any) -> None:
        assert stacks.is_busy(stack), "started with its lock held"
        done.append(("start" if not exists else "restart", stack.project))

    monkeypatch.setattr(stacks, "start", start)
    monkeypatch.setattr(stacks, "check_env_code", lambda stack, root=ROOT, say=print: "sha256:new")
    monkeypatch.setattr(
        stacks, "remove_leftovers", lambda stack: done.append(("sweep", stack.project))
    )
    return done


def test_claim_takes_the_first_free_stack_that_runs_the_code_on_disk(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = fake_pool(
        monkeypatch, {"todo-s1": "sha256:new", "todo-s2": "sha256:old", "todo-s3": "sha256:new"}
    )
    with StackLock(Stack("todo", "todo-s1")):
        stack, lock = stacks.claim("todo", say=lambda _line: None)
    try:
        assert stack.project == "todo-s3", "s1 is busy, s2 is stale"
        assert stacks.is_busy(stack)
        assert done == [("sweep", "todo-s3")], "nothing started; leftovers swept"
    finally:
        lock.release()
    assert not stacks.is_busy(stack)


def test_claim_restarts_a_free_stale_or_stopped_stack_when_none_is_current(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = fake_pool(
        monkeypatch, {"todo-s1": "sha256:new", "todo-s2": None, "todo-s3": "sha256:old"}
    )
    with StackLock(Stack("todo", "todo-s1")):
        stack, lock = stacks.claim("todo", say=lambda _line: None)
    lock.release()
    assert stack.project == "todo-s2"
    assert done == [("build", "todo"), ("restart", "todo-s2"), ("sweep", "todo-s2")]


def test_claim_starts_the_next_stack_when_every_one_is_busy(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    done = fake_pool(monkeypatch, {"todo-s1": "sha256:new", "todo-s2": "sha256:new"})
    with StackLock(Stack("todo", "todo-s1")), StackLock(Stack("todo", "todo-s2")):
        stack, lock = stacks.claim("todo", say=lambda _line: None)
    lock.release()
    assert stack.project == "todo-s3"
    assert done == [("build", "todo"), ("start", "todo-s3"), ("sweep", "todo-s3")]
    # no pooled stack at all: the first one
    done = fake_pool(monkeypatch, {})
    stack, lock = stacks.claim("todo", say=lambda _line: None)
    lock.release()
    assert stack.project == "todo-s1" and done[1] == ("start", "todo-s1")


def test_claim_frees_the_stack_when_starting_it_fails(
    locks: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_pool(monkeypatch, {"todo-s1": None})

    def broken(*_a: Any, **_kw: Any) -> None:
        raise StackError("todo-s1: docker compose up failed")

    monkeypatch.setattr(stacks, "start", broken)
    with pytest.raises(StackError, match="compose up failed"):
        stacks.claim("todo", say=lambda _line: None)
    assert not stacks.is_busy(Stack("todo", "todo-s1"))


# --- foundry run --stack ------------------------------------------------------------------------------


def test_run_on_a_busy_stack_is_refused_and_touches_nothing(
    locks: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def untouched(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("a busy stack must not be checked, swept or used")

    monkeypatch.setattr(stacks, "check_env_code", untouched)
    monkeypatch.setattr(stacks, "remove_leftovers", untouched)
    with StackLock(Stack("todo", "todo-s1")):
        # 4, not 1: a batch tells "another run took this stack" from "the setup is broken"
        assert main(["run", "todo/001", "--stack", "todo-s1"]) == stacks.BUSY_EXIT == 4
    assert "todo-s1 is busy" in capsys.readouterr().err


def test_run_on_a_stale_stack_is_refused_and_frees_the_lock(
    locks: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:old")
    assert main(["run", "todo/001", "--stack", "todo-s1"]) == 1
    assert "uv run foundry stack up todo -n 1" in capsys.readouterr().err
    assert not stacks.is_busy(Stack("todo", "todo-s1"))


def test_run_refuses_another_envs_stack(locks: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "todo/001", "--stack", "calendar-s1"]) == 1
    assert "belongs to env calendar" in capsys.readouterr().err


# --- foundry reset ------------------------------------------------------------------------------------


def _untouched(*_a: Any, **_kw: Any) -> Any:
    raise AssertionError("this stack must not be checked or used")


def _resetting_doors(seen: list[Any]) -> EnvDoors:
    """Control's /reset, faked: it loads whatever world it is asked for."""

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append((request.url.path, body))
        reply = {"status": "reset", "world": body["world"], "now": "2026-04-05T16:40:00"}
        return httpx.Response(200, json=reply)

    return EnvDoors(
        env="todo",
        control_url="http://control",
        api_url="http://api",
        mcp_url="http://mcp/mcp",
        token="t",
        transport=httpx.MockTransport(answer),
    )


def test_reset_loads_a_world_on_a_stack_and_frees_it(
    locks: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[Any] = []
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:new")
    ports = {"frontend": 55004, "control": 55003, "backend": 55001, "mcp": 55002}
    monkeypatch.setattr(stacks, "published_ports", lambda _stack, root=ROOT: ports)
    monkeypatch.setattr(
        EnvDoors, "for_stack", classmethod(lambda _cls, *_a, **_kw: _resetting_doors(seen))
    )
    assert main(["reset", "todo", "--stack", "todo-s1", "--world", "w007"]) == 0
    assert seen == [("/reset", {"world": "w007"})]
    assert capsys.readouterr().out == (
        "todo-s1 is at world w007: Sunday 2026-04-05 16:40. Page: http://127.0.0.1:55004\n"
    )
    assert not stacks.is_busy(Stack("todo", "todo-s1"))


@pytest.mark.parametrize(
    ("world", "says"),
    [
        ("w1", "a world is named w and three digits"),
        ("../w000", "a world is named w and three digits"),
        ("w999", "envs/todo/worlds/w999.sql does not exist"),
    ],
)
def test_reset_refuses_a_bad_world_before_touching_a_stack(
    world: str,
    says: str,
    locks: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(stacks, "check_env_code", _untouched)
    assert main(["reset", "todo", "--stack", "todo-s1", "--world", world]) == 1
    assert says in capsys.readouterr().err


def test_reset_on_a_busy_stack_is_refused(
    locks: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(stacks, "check_env_code", _untouched)
    with StackLock(Stack("todo", "todo-s1")):
        assert main(["reset", "todo", "--stack", "todo-s1", "--world", "w007"]) == 4
    assert "todo-s1 is busy" in capsys.readouterr().err


def test_reset_refuses_a_stale_stack_and_frees_it(
    locks: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_hashes(monkeypatch, on_disk="sha256:new", running="sha256:old")
    assert main(["reset", "todo", "--stack", "todo-s1", "--world", "w007"]) == 1
    assert "uv run foundry stack up todo -n 1" in capsys.readouterr().err
    assert not stacks.is_busy(Stack("todo", "todo-s1"))


# --- the compose files --------------------------------------------------------------------------------


@pytest.mark.parametrize("env", ["todo", "_template"])
def test_the_compose_file_lets_stacks_run_side_by_side(env: str) -> None:
    text = (ROOT / "envs" / env / "compose.yaml").read_text()
    services = yaml.safe_load(text)["services"]
    prefix = "TODO" if env == "todo" else "APP"
    for setting in ("WEB", "API", "MCP", "CONTROL"):
        # `-`, not `:-`: an empty setting means any free port, unset means the default
        assert f"${{{prefix}_{setting}_PORT-" in text
        assert f"${{{prefix}_{setting}_PORT:-" not in text
    for name, service in services.items():
        for port in service.get("ports", []):
            assert port.startswith("127.0.0.1:"), f"{name}: host ports on 127.0.0.1 only"
        if "build" in service:
            # one set of images per env hash, shared by the env's stacks
            assert service["image"].endswith(":${SIMS_IMAGE_TAG:-dev}"), name
    assert services["control"]["labels"] == {"sims.env-hash": "${SIMS_ENV_HASH:-}"}


def test_the_lock_folder_is_not_tracked() -> None:
    assert ".foundry/" in (ROOT / ".gitignore").read_text().splitlines()
