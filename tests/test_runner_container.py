"""The runner in a container, as control starts it (src/foundry/container.py): no Docker needed.

The image's tag, the `docker compose run` command and its environment, stopping a timed-out
container, and the compose files' shape. The probes from inside a real container are in
tests/test_runner_isolation.py.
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


def test_the_compose_command_names_the_runners_variables_without_values(tmp_path: Path) -> None:
    spec = tmp_path / "2026-12-09T10-00-00Z_todo-001_abcdef" / "spec.json"
    command = container.compose_run_command("todo", spec, ["BITDEER_API_KEY", "QVAC_X"])
    assert command[:2] == ["docker", "compose"]
    assert command[2:6] == [
        "-f",
        str(ROOT / "envs/todo/compose.yaml"),
        "-f",
        str(ROOT / "foundry/runner/compose.yaml"),
    ]
    assert command[6:10] == ["run", "--rm", "-T", "--no-deps"]
    assert command[10:12] == ["--name", "foundry-runner-2026-12-09T10-00-00Z_todo-001_abcdef"]
    assert command[12:16] == ["-e", "BITDEER_API_KEY", "-e", "QVAC_X"]
    assert command[16:] == ["runner", "/attempt/spec.json"]


class FakeDocker:
    """Stands in for subprocess.run in foundry.container: records each command and its env."""

    def __init__(self, timeout_on_run: bool = False, code: int = 0) -> None:
        self.calls: list[tuple[list[str], dict[str, str] | None]] = []
        self.timeout_on_run = timeout_on_run
        self.code = code

    def __call__(self, command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        self.calls.append((command, kwargs.get("env")))
        if self.timeout_on_run and "run" in command:
            raise subprocess.TimeoutExpired(command, kwargs.get("timeout") or 0)
        return subprocess.CompletedProcess(command, self.code, "", "")


def start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, docker: FakeDocker
) -> tuple[RunnerExit, Path]:
    monkeypatch.setenv("SIMS_CONTROL_TOKEN", TOKEN)  # as if the user's shell held it
    monkeypatch.setattr(container.subprocess, "run", docker)
    spec = tmp_path / "runs" / "2026-12-09T10-00-00Z_todo-001_abcdef" / "spec.json"
    spec.parent.mkdir(parents=True)
    spec.write_text("{}")
    runner = container.ContainerRunner("todo", "sims-foundry-runner:abc-def")
    env = {"BITDEER_API_KEY": "key123", "QVAC_LLM_VERBOSITY": "0"}
    return runner(spec, env, 5.0), spec


def test_the_container_runner_passes_values_in_the_environment_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    docker = FakeDocker(code=0)
    result, spec = start(tmp_path, monkeypatch, docker)
    assert (result.exit_code, result.reason) == (0, None)
    [(command, env)] = docker.calls
    assert env is not None
    assert "key123" not in " ".join(command) and TOKEN not in " ".join(command)
    assert "SIMS_CONTROL_TOKEN" not in command, "never named for the runner"
    assert [command[i + 1] for i, a in enumerate(command) if a == "-e"] == [
        "BITDEER_API_KEY",
        "QVAC_LLM_VERBOSITY",
    ]
    assert env["BITDEER_API_KEY"] == "key123"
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
    assert docker.calls[-1][0] == [
        "docker",
        "rm",
        "-f",
        "foundry-runner-2026-12-09T10-00-00Z_todo-001_abcdef",
    ]


def test_a_runner_exit_code_comes_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _spec = start(tmp_path, monkeypatch, FakeDocker(code=1))
    assert (result.exit_code, result.reason) == (1, None)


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
