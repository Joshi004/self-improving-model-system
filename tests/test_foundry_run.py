"""One attempt as control runs it (src/foundry/attempt.py), with fake doors and a fake runner.

No Docker, no node, no model: the fakes stand in for the env's doors and for foundry/runner/run.ts.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from foundry.attempt import RunnerExit, attempt_id, run_attempt, runner_env
from foundry.control import ControlError, Health
from foundry.models import ModelChoice, choose_model
from foundry.task import load_task

TOKEN = "s3cret-control-token-4711"
HEALTHY = Health(ok=True, services={"db": "ok", "backend": "ok", "mcp": "ok"})
DOWN = Health(ok=False, services=None, error="ConnectError: Connection refused")
REMOTE = ModelChoice(
    name="glm-5.3-flash",
    source="config",
    entry={
        "type": "remote",
        "id": "zai-org/GLM-5.3-Flash",
        "student": "Qwen3.5-2B-Q4_K_M",
        "ctxSize": 32768,
        "budget": {"requests": 60, "tokens": 1500000},
    },
)
# what a user's shell might hold: none of it may reach the runner except PATH, HOME and QVAC_*
SHELL = {
    "PATH": "/usr/bin",
    "HOME": "/home/me",
    "QVAC_LLM_VERBOSITY": "0",
    "SIMS_CONTROL_TOKEN": TOKEN,
    "OTHER_SECRET": "x",
}


@dataclass
class FakeDoors:
    health_before: Health = HEALTHY
    health_after: Health = HEALTHY
    passed: bool = True
    verify_error: str | None = None
    env: str = "todo"
    mcp_url: str = "http://localhost:8100/mcp"
    token: str = TOKEN
    calls: list[str] = field(default_factory=list)

    def health(self) -> Health:
        self.calls.append("health")
        return self.health_before if self.calls.count("health") == 1 else self.health_after

    def reset(self) -> None:
        self.calls.append("reset")

    def world_today(self) -> str:
        self.calls.append("today")
        return "2026-12-03"

    def verify(self, task_id: str) -> dict[str, Any]:
        self.calls.append("verify")
        if self.verify_error:
            raise ControlError(self.verify_error)
        details = {"today": "2026-12-03"}
        return {
            "task": task_id,
            "passed": self.passed,
            "reasons": [],
            "warnings": [],
            "details": details,
        }


@dataclass
class FakeRunner:
    """Records what it was given, and writes a report as run.ts does (or not)."""

    infra_reasons: list[str] = field(default_factory=list)
    write_report: bool = True
    exit_code: int | None = 0
    reason: str | None = None
    spec: dict[str, Any] | None = None
    spec_text: str = ""
    env: dict[str, str] | None = None

    def __call__(self, spec: Path, env: dict[str, str], timeout: float) -> RunnerExit:
        self.spec_text = spec.read_text()
        self.spec = json.loads(self.spec_text)
        self.env = env
        if self.write_report:
            report = {
                "v": 1,
                "attemptId": self.spec["attemptId"],
                "infraReasons": self.infra_reasons,
                "toolCalls": 3,
                "toolsHash": "sha256:tools",
                "clock": {"today": "2026-12-03", "stampedAt": "2026-12-03T10:00:00+00:00"},
                "harness": {"commit": "abc", "dirty": False},
                "wire": "wire.jsonl",
                "modelLog": "model.jsonl",
                "bridge": {"calls": [{"outcome": "ok"}], "infra": {"ok": True, "reasons": []}},
                "modelReport": None,
            }
            (spec.parent / "runner-report.json").write_text(json.dumps(report))
        return RunnerExit(self.exit_code, self.reason, 5)


def attempt(tmp_path: Path, doors: FakeDoors, runner: FakeRunner, choice: ModelChoice = REMOTE):
    return run_attempt(
        load_task("todo/001"),
        choice,
        doors,  # type: ignore[arg-type]
        start_runner=runner,
        environ=SHELL,
        out_root=tmp_path,
        say=lambda _line: None,
    )


def test_a_clean_attempt_passes_and_records_everything(tmp_path: Path) -> None:
    doors, runner = FakeDoors(), FakeRunner()
    result = attempt(tmp_path, doors, runner)
    assert (result.labelled.label, result.exit_code) == ("PASS", 0)
    assert doors.calls == ["health", "reset", "today", "health", "verify"]

    summary = json.loads((result.dir / "attempt.json").read_text())
    task = load_task("todo/001")
    assert summary["taskHash"] == task.hash
    assert summary["toolsHash"] == "sha256:tools"
    assert summary["clock"]["today"] == "2026-12-03"
    assert summary["modelChoice"] == {"name": "glm-5.3-flash", "type": "remote", "source": "config"}
    assert summary["model"] == "Qwen3.5-2B-Q4_K_M"
    assert summary["runner"]["exitCode"] == 0


def test_a_failed_verdict_is_fail(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(passed=False), FakeRunner())
    assert (result.labelled.label, result.exit_code) == ("FAIL", 2)


def test_the_spec_carries_the_task_and_model(tmp_path: Path) -> None:
    runner = FakeRunner()
    attempt(tmp_path, FakeDoors(), runner)
    task = load_task("todo/001")
    spec = runner.spec
    assert spec["task"] == {"id": "todo/001", "env": "todo", "hash": task.hash}
    assert spec["prompt"] == task.prompt
    assert spec["today"] == "2026-12-03"
    assert spec["tools"] == list(task.tools)
    assert spec["run"] == {"defer": True, "maxToolRounds": 10}
    assert spec["mcp"] == {"name": "todo", "url": "http://localhost:8100/mcp"}
    assert spec["model"] == REMOTE.as_spec()


def test_the_runner_gets_no_control_token(tmp_path: Path) -> None:
    runner = FakeRunner()
    attempt(tmp_path, FakeDoors(), runner)
    assert TOKEN not in runner.spec_text
    assert "SIMS_CONTROL_TOKEN" not in runner.spec_text
    assert "SIMS_CONTROL_TOKEN" not in runner.env
    assert TOKEN not in runner.env.values()
    # only what the harness needs comes through from the shell
    assert set(runner.env) - {"BITDEER_API_KEY", "BITDEER_BASE_URL"} == {
        "PATH",
        "HOME",
        "QVAC_LLM_VERBOSITY",
    }


def test_runner_env_holds_the_model_key_only_for_a_remote_model(tmp_path: Path) -> None:
    sims_env = tmp_path / ".env"
    sims_env.write_text("BITDEER_API_KEY=key123\nSIMS_CONTROL_TOKEN=nope\n")
    remote = runner_env(REMOTE, environ=SHELL, sims_env=sims_env)
    assert remote["BITDEER_API_KEY"] == "key123" and "SIMS_CONTROL_TOKEN" not in remote
    local = ModelChoice(name="local", source="--model", entry={"type": "local", "id": "Qwen"})
    assert "BITDEER_API_KEY" not in runner_env(local, environ=SHELL, sims_env=sims_env)


def test_an_env_down_before_the_start_is_infra_and_nothing_runs(tmp_path: Path) -> None:
    doors, runner = FakeDoors(health_before=DOWN), FakeRunner()
    result = attempt(tmp_path, doors, runner)
    assert (result.labelled.label, result.exit_code) == ("INFRA", 3)
    assert result.labelled.reasons[0].startswith("env unhealthy before start")
    assert doors.calls == ["health"], "no reset, no verify"
    assert runner.spec is None, "the runner never started"
    assert json.loads((result.dir / "attempt.json").read_text())["label"] == "INFRA"


def test_a_runner_without_a_report_is_infra(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(), FakeRunner(write_report=False, exit_code=1))
    assert result.labelled.label == "INFRA"
    assert "runner wrote no report (exit code 1)" in result.labelled.reasons


def test_a_runner_infra_reason_outweighs_a_pass(tmp_path: Path) -> None:
    reason = "bridge setup failed: expected 5 tools, got 4"
    result = attempt(tmp_path, FakeDoors(passed=True), FakeRunner(infra_reasons=[reason]))
    assert result.labelled.label == "INFRA" and result.labelled.reasons == [reason]


def test_a_timed_out_runner_is_infra_and_still_verified(tmp_path: Path) -> None:
    doors = FakeDoors()
    runner = FakeRunner(write_report=False, exit_code=None, reason="runner timed out after 1 s")
    result = attempt(tmp_path, doors, runner)
    assert result.labelled.label == "INFRA"
    assert "runner timed out after 1 s" in result.labelled.reasons
    assert doors.calls[-1] == "verify"


def test_a_failed_verify_is_infra(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(verify_error="/verify: HTTP 500 boom"), FakeRunner())
    assert result.labelled.reasons == ["verify failed: /verify: HTTP 500 boom"]


def test_the_attempt_id() -> None:
    from datetime import UTC, datetime

    task = load_task("todo/001")
    one = attempt_id(task, datetime(2026, 12, 9, 14, 2, 11, tzinfo=UTC))
    assert re.fullmatch(r"2026-12-09T14-02-11Z_todo-001_[0-9a-f]{6}", one)
    assert one != attempt_id(task, datetime(2026, 12, 9, 14, 2, 11, tzinfo=UTC))


def test_choose_model(tmp_path: Path) -> None:
    config = tmp_path / "runner.json"
    config.write_text(
        json.dumps(
            {
                "model": "big",
                "models": {
                    "local": {"type": "local", "id": "Qwen"},
                    "big": {"type": "remote", "id": "x/big", "student": "Qwen", "ctxSize": 8192},
                },
                "budget": {"requests": 5, "tokens": 100},
            }
        )
    )
    chosen = choose_model(None, config)
    assert (chosen.name, chosen.source) == ("big", "config")
    assert chosen.entry["budget"] == {"requests": 5, "tokens": 100}
    assert choose_model("local", config).as_spec() == {
        "name": "local",
        "source": "--model",
        "entry": {"type": "local", "id": "Qwen"},
    }
    with pytest.raises(ValueError, match="unknown model 'nope'; known: local, big"):
        choose_model("nope", config)


def test_the_shipped_config_resolves() -> None:
    chosen = choose_model()
    assert chosen.source == "config"
    if chosen.remote:
        assert "budget" in chosen.entry
