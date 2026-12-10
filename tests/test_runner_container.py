"""The runner in a container, as control starts it (src/foundry/container.py): no Docker needed.

The image's tag, the `docker compose run` command and its environment, stopping a timed-out
container, the model proxy's start, wait and removal (2.6), and the compose files' shape. The probes
from inside a real container are in tests/test_runner_isolation.py.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

from foundry import container
from foundry.attempt import RunnerExit
from foundry.cli import main
from foundry.task import ROOT

TOKEN = "s3cret-control-token-4711"


def git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "-C", str(cwd), *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def trees(tmp_path: Path) -> tuple[Path, Path]:
    """A SIMS-like root and a harness checkout, each its own git repo with one commit."""
    root, harness = tmp_path / "sims", tmp_path / "harness"
    for repo, files in [
        (
            root,
            {
                "foundry/runner/run.ts": "run",
                "foundry/runner/Dockerfile": "FROM x",
                ".nvmrc": "24.23.0",
                "config/runner.json": "{}",
                "docs/notes.md": "not image code",
            },
        ),
        (harness, {"index.ts": "harness"}),
    ]:
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text)
        git(repo, "init", "-q")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "one")
    return root, harness


def test_the_tag_names_the_harness_commit_and_the_runner_code(trees: tuple[Path, Path]) -> None:
    root, harness = trees
    tag = container.image_tag(root, harness)
    assert re.fullmatch(r"sims-foundry-runner:[0-9a-f]{12}-[0-9a-f]{12}", tag)
    assert container.image_tag(root, harness) == tag, "the same code, the same tag"

    (root / "docs/notes.md").write_text("changed")
    assert container.image_tag(root, harness) == tag, "a file outside the image changes nothing"

    for name in ["foundry/runner/run.ts", "foundry/runner/Dockerfile", ".nvmrc"]:
        before = container.image_tag(root, harness)
        (root / name).write_text((root / name).read_text() + " changed")
        assert container.image_tag(root, harness) != before, name

    (root / "foundry/runner/new.ts").write_text("a new file, not yet added to git")
    assert container.image_tag(root, harness) != tag


def test_a_dirty_harness_gets_its_changes_in_the_tag(trees: tuple[Path, Path]) -> None:
    root, harness = trees
    clean = container.image_tag(root, harness)
    (harness / "index.ts").write_text("edited")
    dirty = container.image_tag(root, harness)
    assert dirty.startswith(clean + "-d") and len(dirty) == len(clean) + 10
    (harness / "index.ts").write_text("edited again")
    assert container.image_tag(root, harness) != dirty, "another change, another tag"
    (harness / "index.ts").write_text("harness")
    (harness / "extra.ts").write_text("untracked")
    assert container.image_tag(root, harness) not in (clean, dirty)


ATTEMPT = "2026-12-09T10-00-00Z_todo-001_abcdef"
RUNNER = f"foundry-runner-{ATTEMPT}"
PROXY = f"foundry-proxy-{ATTEMPT}"
KEYS = {"BITDEER_API_KEY": "key123"}


def test_the_compose_command_names_the_runners_variables_without_values(tmp_path: Path) -> None:
    spec = tmp_path / ATTEMPT / "spec.json"
    command = container.compose_run_command("todo", spec, ["BITDEER_API_KEY", "QVAC_X"])
    assert command[:2] == ["docker", "compose"]
    assert command[2:8] == [
        "-p",
        container.project_name("todo"),
        "-f",
        str(ROOT / "envs/todo/compose.yaml"),
        "-f",
        str(ROOT / "foundry/runner/compose.yaml"),
    ]
    assert command[8:12] == ["run", "--rm", "-T", "--no-deps"]
    assert command[12:14] == ["--name", "foundry-runner-2026-12-09T10-00-00Z_todo-001_abcdef"]
    assert command[14:18] == ["-e", "BITDEER_API_KEY", "-e", "QVAC_X"]
    assert command[18:] == ["runner", "/attempt/spec.json"]


def test_on_a_stack_the_runner_and_the_proxy_join_that_stacks_project(tmp_path: Path) -> None:
    spec = tmp_path / ATTEMPT / "spec.json"
    run = container.compose_run_command("todo", spec, [], project="todo-s2")
    proxy = container.compose_proxy_command("todo", spec, [], project="todo-s2")
    assert run[2:4] == proxy[2:4] == ["-p", "todo-s2"]


class FakeDocker:
    """Stands in for subprocess.run in foundry.container: records each command and its env.

    `inspect` answers with the proxy's states in turn (the last one repeats), `logs` with `logs`.
    """

    def __init__(
        self,
        timeout_on_run: bool = False,
        code: int = 0,
        proxy_code: int = 0,
        states: tuple[str, ...] = ("running starting", "running healthy"),
        logs: str = "",
        interrupt_on_run: bool = False,
        oserror_on_run: bool = False,
        rm_code: int = 0,
    ) -> None:
        self.calls: list[tuple[list[str], dict[str, str] | None]] = []
        self.timeout_on_run = timeout_on_run
        self.interrupt_on_run = interrupt_on_run
        self.oserror_on_run = oserror_on_run
        self.rm_code = rm_code
        self.code = code
        self.proxy_code = proxy_code
        self.states = list(states)
        self.logs = logs

    def __call__(self, command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((command, kwargs.get("env")))
        if command[1] == "inspect":
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return subprocess.CompletedProcess(command, 0 if state else 1, state, "")
        if command[1] == "logs":
            return subprocess.CompletedProcess(command, 0, self.logs, "")
        if command[1] == "rm":
            err = "Error response from daemon: cannot remove" if self.rm_code else ""
            return subprocess.CompletedProcess(command, self.rm_code, "", err)
        if command[-1] == "model-proxy":
            return subprocess.CompletedProcess(command, self.proxy_code, "id\n", "proxy err")
        if "run" in command and self.timeout_on_run:
            raise subprocess.TimeoutExpired(command, kwargs.get("timeout") or 0)
        if "run" in command and self.interrupt_on_run:
            raise KeyboardInterrupt
        if "run" in command and self.oserror_on_run:
            raise OSError("docker: not found")
        return subprocess.CompletedProcess(command, self.code, "", "")

    def commands(self) -> list[list[str]]:
        return [command for command, _env in self.calls]

    def runs(self) -> list[tuple[list[str], dict[str, str] | None]]:
        return [(command, env) for command, env in self.calls if "run" in command]


def start(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    docker: FakeDocker,
    proxy: dict[str, str] | None = None,
    wait_s: float = 5.0,
) -> tuple[RunnerExit, Path]:
    monkeypatch.setenv("SIMS_CONTROL_TOKEN", TOKEN)  # as if the user's shell held it
    monkeypatch.setattr(container.subprocess, "run", docker)
    monkeypatch.setattr(container.time, "sleep", lambda _s: None)
    spec = tmp_path / "runs" / ATTEMPT / "spec.json"
    spec.parent.mkdir(parents=True)
    spec.write_text("{}")
    runner = container.ContainerRunner("todo", "sims-foundry-runner:abc-def", proxy_wait_s=wait_s)
    env = {"QVAC_LLM_VERBOSITY": "0"}
    return runner(spec, env, 5.0, proxy=proxy), spec


def test_the_container_runner_passes_values_in_the_environment_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(code=0)
    result, spec = start(tmp_path, monkeypatch, docker)
    assert (result.exit_code, result.reason) == (0, None)
    [(command, env)] = docker.runs()
    assert env is not None
    assert TOKEN not in " ".join(command)
    assert "SIMS_CONTROL_TOKEN" not in command, "never named for the runner"
    assert [command[i + 1] for i, a in enumerate(command) if a == "-e"] == ["QVAC_LLM_VERBOSITY"]
    assert env["QVAC_LLM_VERBOSITY"] == "0"
    assert env["FOUNDRY_RUNNER_IMAGE"] == "sims-foundry-runner:abc-def"
    assert env["FOUNDRY_ATTEMPT_DIR"] == str(spec.parent.resolve())
    assert env["FOUNDRY_WORKSPACE_DIR"] == str(spec.parent.resolve() / "workspace")
    assert (spec.parent / "workspace").is_dir()
    assert env["FOUNDRY_UID"].isdigit() and env["FOUNDRY_GID"].isdigit()


def test_a_timed_out_container_is_removed_by_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(timeout_on_run=True)
    result, _spec = start(tmp_path, monkeypatch, docker)
    assert result.exit_code is None
    assert result.reason == "runner timed out after 5 s and was stopped"
    assert docker.calls[-1][0] == ["docker", "rm", "-f", RUNNER]


def test_a_runner_exit_code_comes_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _spec = start(tmp_path, monkeypatch, FakeDocker(code=1))
    assert (result.exit_code, result.reason) == (1, None)


# --- stop before verify (phase 3.1) -------------------------------------------------------------


@pytest.mark.parametrize("how", ["exit 0", "exit 1", "compose client failed", "timeout", "ctrl-c"])
@pytest.mark.parametrize("keys", [None, KEYS], ids=["no proxy", "proxy"])
def test_the_runner_and_proxy_are_removed_by_name_on_every_exit_path(
    how: str, keys: dict[str, str] | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(
        code=1 if how == "exit 1" else 0,
        oserror_on_run=how == "compose client failed",
        timeout_on_run=how == "timeout",
        interrupt_on_run=how == "ctrl-c",
    )
    result, _spec = start(tmp_path, monkeypatch, docker, proxy=keys)
    removed = [c[3] for c in docker.commands() if c[:3] == ["docker", "rm", "-f"]]
    assert RUNNER in removed
    assert (PROXY in removed) == (keys is not None)
    # the removal is the last thing done, so verify (after this returns) sees no runner
    assert docker.commands()[-1][:3] == ["docker", "rm", "-f"]
    if how.startswith("exit"):
        assert result.reason is None


def test_a_runner_that_cannot_be_removed_is_an_infra_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _spec = start(tmp_path, monkeypatch, FakeDocker(code=0, rm_code=1))
    assert result.exit_code == 0
    assert result.reason is not None
    assert result.reason.startswith("could not be removed before verify: " + RUNNER)


# --- the model proxy (phase 2.6) ----------------------------------------------------------------


def test_the_proxy_gets_the_key_the_runner_does_not_and_it_is_removed_after(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(code=0)
    result, _spec = start(tmp_path, monkeypatch, docker, proxy=KEYS)
    assert (result.exit_code, result.reason) == (0, None)
    (proxy_cmd, proxy_env), (runner_cmd, runner_env) = docker.runs()
    assert proxy_cmd[:8] == ["docker", "compose", *container.compose_files("todo")]
    assert proxy_cmd[8:] == [
        "run",
        "-d",
        "--no-deps",
        "--name",
        PROXY,
        "-e",
        "BITDEER_API_KEY",
        "model-proxy",
    ]
    # the value only in the proxy's compose environment, never on a command line
    assert proxy_env is not None and proxy_env["BITDEER_API_KEY"] == "key123"
    assert all("key123" not in " ".join(command) for command in docker.commands())
    # the runner: started after the proxy is healthy, and not given the key
    assert runner_cmd[-2:] == ["runner", "/attempt/spec.json"]
    assert "BITDEER_API_KEY" not in runner_cmd
    assert runner_env is not None and runner_env.get("BITDEER_API_KEY") != "key123"
    commands = docker.commands()
    inspects = [i for i, c in enumerate(commands) if c[1] == "inspect"]
    assert inspects and max(inspects) < commands.index(runner_cmd), "healthy before the runner"
    assert commands[-1] == ["docker", "rm", "-f", PROXY]


def test_an_unhealthy_proxy_is_infra_and_no_runner_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(
        states=("exited",), logs="model proxy: BITDEER_API_KEY is not set in SIMS/.env"
    )
    result, _spec = start(tmp_path, monkeypatch, docker, proxy={})
    assert result.exit_code is None
    assert result.reason == (
        "model proxy did not start (exited): model proxy: BITDEER_API_KEY is not set in SIMS/.env"
    )
    assert [c for c, _e in docker.runs() if "runner" in c] == []
    assert docker.commands()[-1] == ["docker", "rm", "-f", PROXY]


def test_a_proxy_that_never_gets_healthy_is_given_up_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = iter(range(1000))
    monkeypatch.setattr(container.time, "monotonic", lambda: float(next(clock)))
    docker = FakeDocker(states=("running starting",))
    result, _spec = start(tmp_path, monkeypatch, docker, proxy=KEYS, wait_s=5.0)
    assert result.reason is not None
    assert result.reason.startswith("model proxy did not start (not healthy after 5 s)")
    assert [c for c, _e in docker.runs() if "runner" in c] == []
    assert docker.commands()[-1] == ["docker", "rm", "-f", PROXY]


def test_a_proxy_compose_failure_is_infra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker(proxy_code=1)
    result, _spec = start(tmp_path, monkeypatch, docker, proxy=KEYS)
    assert result.reason == "model proxy did not start: proxy err"
    assert docker.commands()[-1] == ["docker", "rm", "-f", PROXY]


@pytest.mark.parametrize("how", ["timeout", "ctrl-c"])
def test_the_proxy_is_removed_when_the_runner_is_stopped(
    how: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(timeout_on_run=how == "timeout", interrupt_on_run=how == "ctrl-c")
    result, _spec = start(tmp_path, monkeypatch, docker, proxy=KEYS)
    assert result.exit_code is None
    commands = docker.commands()
    assert ["docker", "rm", "-f", RUNNER] in commands
    assert commands[-1] == ["docker", "rm", "-f", PROXY]


def test_no_proxy_without_model_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    docker = FakeDocker()
    start(tmp_path, monkeypatch, docker, proxy=None)
    assert all(
        "model-proxy" not in command and PROXY not in command for command in docker.commands()
    )


# --- the files ----------------------------------------------------------------------------------


def test_the_image_pins_the_same_node_and_bun_as_the_host() -> None:
    dockerfile = (ROOT / "foundry/runner/Dockerfile").read_text()
    node = re.search(r"^ARG NODE_VERSION=(\S+)$", dockerfile, re.MULTILINE)
    bun = re.search(r"^ARG BUN_VERSION=(\S+)$", dockerfile, re.MULTILINE)
    setup = re.search(
        r"^BUN_VERSION=(\S+)", (ROOT / "scripts/setup-harness.sh").read_text(), re.MULTILINE
    )
    assert node and bun and setup
    assert node.group(1) == (ROOT / ".nvmrc").read_text().strip().lstrip("v")
    assert bun.group(1) == setup.group(1)


def test_the_runner_service_is_on_the_agent_network_only_and_gets_nothing_from_the_env() -> None:
    compose = yaml.safe_load((ROOT / "foundry/runner/compose.yaml").read_text())
    runner = compose["services"]["runner"]
    assert runner["networks"] == ["agent"]
    assert runner["profiles"] == ["runner"]
    assert "env_file" not in runner and "ports" not in runner and "build" not in runner
    assert runner["environment"] == {"HOME": "/tmp/home"}
    # no relative path: they would resolve from envs/<env>/
    for volume in runner["volumes"]:
        assert volume.startswith("${FOUNDRY_"), volume


@pytest.mark.parametrize("env", ["todo", "_template"])
def test_only_mcp_is_on_the_agent_network(env: str) -> None:
    compose = yaml.safe_load((ROOT / "envs" / env / "compose.yaml").read_text())
    assert set(compose["networks"]) == {"app", "agent"}
    for name, service in compose["services"].items():
        want = ["app", "agent"] if name == "mcp" else ["app"]
        assert service.get("networks") == want, name


@pytest.mark.parametrize("env", ["todo", "_template"])
def test_the_mcp_server_accepts_its_agent_network_host(env: str) -> None:
    # the runner sends Host mcp:8000 (foundry.control.AGENT_MCP_URL); other names get a 421
    server = (ROOT / "envs" / env / "mcp" / "server.py").read_text()
    assert '"mcp:*"' in server


def test_a_local_model_is_refused_without_host(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "todo/001", "--model", "local"]) == 1
    assert "local models run on the host, add --host" in capsys.readouterr().err
