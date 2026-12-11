"""One attempt as control runs it (src/foundry/attempt.py), with fake doors and a fake runner.

No Docker, no node, no model: the fakes stand in for the env's doors and for foundry/runner/run.ts.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import pytest

from foundry import show, trajectory
from foundry.attempt import (
    HOST,
    MODEL_KEYS,
    Placement,
    RunnerExit,
    attempt_id,
    model_keys,
    run_attempt,
    runner_env,
)
from foundry.control import ControlError, Health, WorldClock
from foundry.events import EVENTS_FILE, EventLog, read_events, validate
from foundry.models import ModelChoice, choose_model
from foundry.provenance import HARNESS_DIR, git_pin, harness_pin, harness_warnings
from foundry.task import Task, load_task

TOKEN = "s3cret-control-token-4711"
HEALTHY = Health(ok=True, services={"db": "ok", "backend": "ok", "mcp": "ok"})
W000 = WorldClock(today="2026-12-03", time="10:00:00", world="w000")
W001 = WorldClock(today="2027-03-15", time="18:30:00", world="w001")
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
    agent_mcp_url: str = "http://mcp:8000/mcp"
    token: str = TOKEN
    # the world the app reports after any reset, and the clock the verifier is given
    clock: WorldClock = W000
    verifier_clock: str | None = None
    calls: list[str] = field(default_factory=list)
    worlds: list[str] = field(default_factory=list)

    def health(self) -> Health:
        self.calls.append("health")
        return self.health_before if self.calls.count("health") == 1 else self.health_after

    def reset(self, world: str = "w000") -> dict[str, Any]:
        self.calls.append("reset")
        self.worlds.append(world)
        return {"status": "reset", "world": world, "now": self.clock.now}

    def world_clock(self) -> WorldClock:
        self.calls.append("clock")
        return self.clock

    def verify(self, task_id: str) -> dict[str, Any]:
        self.calls.append("verify")
        if self.verify_error:
            raise ControlError(self.verify_error)
        details = {"today": self.clock.today, "clock": self.verifier_clock or self.clock.now}
        return {
            "task": task_id,
            "passed": self.passed,
            "reasons": [],
            "warnings": [],
            "details": details,
        }


@dataclass
class FakeRunner:
    """Records what it was given, and appends its lines to the event log as run.ts does (or not)."""

    infra_reasons: list[str] = field(default_factory=list)
    write_report: bool = True
    # a runner killed mid-line: its last line has no end
    cut_off: bool = False
    exit_code: int | None = 0
    reason: str | None = None
    spec: dict[str, Any] | None = None
    spec_text: str = ""
    env: dict[str, str] | None = None
    # the model keys for the attempt's model proxy, when control asked for one
    proxy: dict[str, str] | None = None

    def __call__(
        self,
        spec: Path,
        env: dict[str, str],
        timeout: float,
        *,
        proxy: dict[str, str] | None = None,
    ) -> RunnerExit:
        self.spec_text = spec.read_text()
        self.spec = json.loads(self.spec_text)
        self.env = env
        self.proxy = proxy
        log = EventLog(spec.parent / EVENTS_FILE, next_seq=self.spec["log"]["nextSeq"])
        start = {
            "spec": 4,
            "attemptId": self.spec["attemptId"],
            "node": "v24",
            "platform": "darwin",
            "arch": "arm64",
        }
        log.append("runner", "start", start)
        log.append(
            "harness",
            "content",
            {"round": 1, "text": "Done.", "pieces": 2, "tStart": "x", "tEnd": "y"},
        )
        if self.write_report:
            report = {
                "attemptId": self.spec["attemptId"],
                "infraReasons": self.infra_reasons,
                "toolCalls": 3,
                "toolsHash": "sha256:tools",
                "clock": {
                    "today": self.spec["today"],
                    "stampedAt": f"{self.spec['today']}T{self.spec['time']}+00:00",
                },
                "startedAt": "2026-12-09T10:00:00.000Z",
                "durationMs": 5,
                "bridge": {
                    "setup": [],
                    "calls": [{"outcome": "ok"}, {"outcome": "ok"}, {"outcome": "tool_error"}],
                    "infra": {"ok": True, "reasons": []},
                },
                "modelReport": None,
            }
            log.append("runner", "report", report)
        if self.cut_off:
            with log.path.open("a") as out:
                out.write('{"v":1,"seq":99,"t":"2026-12-09T10:0')
        return RunnerExit(self.exit_code, self.reason, 5)


def attempt(
    tmp_path: Path,
    doors: FakeDoors,
    runner: FakeRunner,
    choice: ModelChoice = REMOTE,
    said: list[str] | None = None,
    place: Placement = HOST,
    task: Task | None = None,
    world: str = "w000",
):
    return run_attempt(
        task or load_task("todo/001"),
        choice,
        doors,  # type: ignore[arg-type]
        start_runner=runner,
        place=place,
        environ=SHELL,
        out_root=tmp_path,
        say=(said.append if said is not None else lambda _line: None),
        world=world,
    )


def test_a_clean_attempt_passes_and_records_everything(tmp_path: Path) -> None:
    doors, runner = FakeDoors(), FakeRunner()
    result = attempt(tmp_path, doors, runner)
    assert (result.labelled.label, result.exit_code) == ("PASS", 0)
    assert doors.calls == ["health", "reset", "clock", "health", "verify"]
    assert doors.worlds == ["w000"], "no world given: w000"

    summary = json.loads((result.dir / "attempt.json").read_text())
    task = load_task("todo/001")
    assert summary["taskHash"] == task.hash
    assert summary["toolsHash"] == "sha256:tools"
    assert summary["clock"]["today"] == "2026-12-03"
    assert summary["clock"]["now"] == "2026-12-03T10:00:00"
    assert summary["world"] == "w000"
    assert summary["modelChoice"] == {"name": "glm-5.3-flash", "type": "remote", "source": "config"}
    assert summary["model"] == "Qwen3.5-2B-Q4_K_M"
    assert summary["runner"]["exitCode"] == 0
    assert summary["toolOutcomes"] == {"ok": 2, "tool_error": 1, "infra": 0}
    assert summary["log"] == "events.jsonl"
    for old in ("runner-report.json", "wire.jsonl", "model.jsonl"):
        assert not (result.dir / old).exists()


def test_the_stack_is_recorded_in_the_header_and_the_summary(tmp_path: Path) -> None:
    on = {"name": "todo-s2", "own": False, "project": "todo-s2", "envHash": "sha256:abc"}
    said: list[str] = []
    result = run_attempt(
        load_task("todo/001"),
        REMOTE,
        FakeDoors(),  # type: ignore[arg-type]
        start_runner=FakeRunner(),
        environ=SHELL,
        out_root=tmp_path,
        say=said.append,
        stack=on,
    )
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    assert read_events(log)[0]["data"]["stack"] == on
    assert json.loads((result.dir / "attempt.json").read_text())["stack"] == on
    assert "stack: todo-s2" in said[0]
    shown = show.render(trajectory.load(str(result.dir)), color=False)
    assert "todo-s2  env code" in shown


def test_a_batch_attempt_keeps_its_given_id_and_records_its_batch(tmp_path: Path) -> None:
    given = "2026-12-11T10-02-11Z_todo-001_1a2b3c"
    ref = {"id": "2026-12-11T10-00-00Z_9f8e7d", "n": 37}
    said: list[str] = []
    result = run_attempt(
        load_task("todo/001"),
        REMOTE,
        FakeDoors(),  # type: ignore[arg-type]
        start_runner=FakeRunner(),
        environ=SHELL,
        out_root=tmp_path,
        say=said.append,
        attempt=given,
        batch=ref,
    )
    assert result.attempt_id == given and result.dir == tmp_path / given
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    assert read_events(log)[0]["data"]["batch"] == ref
    assert json.loads((result.dir / "attempt.json").read_text())["batch"] == ref
    assert f"batch: {ref['id']} #37" in said[0]
    shown = show.render(trajectory.load(str(result.dir)), color=False)
    assert f"{ref['id']}  #37" in shown


def test_the_world_is_reset_to_stamped_and_recorded(tmp_path: Path) -> None:
    doors, runner = FakeDoors(clock=W001), FakeRunner()
    said: list[str] = []
    result = attempt(tmp_path, doors, runner, said=said, world="w001")
    assert result.labelled.label == "PASS"
    assert doors.worlds == ["w001"]
    # the runner stamps the model's turn with the world's date and time
    assert (runner.spec["today"], runner.spec["time"]) == ("2027-03-15", "18:30:00")
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    events = read_events(log)
    assert events[0]["data"]["world"] == "w001"
    reset = next(e for e in events if e["kind"] == "reset")["data"]
    assert reset == {"ok": True, "world": "w001", "now": "2027-03-15T18:30:00"}
    read = next(e for e in events if e["kind"] == "today")["data"]
    assert read == {
        "today": "2027-03-15",
        "now": "2027-03-15T18:30:00",
        "world": "w001",
        "prompt": "Mark every overdue task in my Home list as done.",
        "source": "GET /meta/today",
    }
    summary = json.loads((result.dir / "attempt.json").read_text())
    assert summary["world"] == "w001"
    assert summary["clock"]["now"] == "2027-03-15T18:30:00"
    assert "world: w001" in said[0]
    shown = show.render(trajectory.load(str(result.dir)), color=False)
    assert re.search(r"world\s+w001", shown)
    assert "2027-03-15 18:30:00 (GET /meta/today)" in shown


def test_date_slots_are_filled_from_the_worlds_today_after_the_reset(tmp_path: Path) -> None:
    task = replace(
        load_task("todo/001"), prompt="Book it for {+8d}, or {next saturday} at the latest."
    )
    doors, runner, said = FakeDoors(clock=W001), FakeRunner(), []
    result = attempt(tmp_path, doors, runner, said=said, task=task, world="w001")
    assert result.labelled.label == "PASS"
    # w001's today is Monday 2027-03-15
    filled = "Book it for Tuesday 23 March, or Saturday 20 March at the latest."
    assert runner.spec["prompt"] == filled
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    events = read_events(log)
    assert events[0]["data"]["prompt"] == task.prompt, "the first line keeps it as written"
    assert next(e for e in events if e["kind"] == "today")["data"]["prompt"] == filled
    summary = json.loads((result.dir / "attempt.json").read_text())
    assert (summary["prompt"], summary["filledPrompt"]) == (task.prompt, filled)
    # the terminal shows the user's turn once it is known, after the reset
    assert "user:" not in said[0]
    assert [line for line in said if line.startswith("user:")] == [f"user: {filled}\n"]


def test_a_date_across_the_new_year_gives_its_year(tmp_path: Path) -> None:
    task = replace(load_task("todo/001"), prompt="Due {+8d}.")
    eve = WorldClock(today="2026-12-31", time="18:16:00", world="w025")
    runner = FakeRunner()
    attempt(tmp_path, FakeDoors(clock=eve), runner, task=task, world="w025")
    assert runner.spec["prompt"] == "Due Friday 8 January 2027."


def test_without_a_reset_the_terminal_shows_the_prompt_as_written(tmp_path: Path) -> None:
    said: list[str] = []
    result = attempt(tmp_path, FakeDoors(health_before=DOWN), FakeRunner(), said=said)
    assert result.labelled.label == "INFRA"
    assert [line for line in said if line.startswith("user:")] == [
        "user: Mark every overdue task in my Home list as done.\n"
    ]


def test_an_app_on_another_world_than_the_reset_is_infra_and_runs_nothing(tmp_path: Path) -> None:
    # the reset said w001, but the app's tools would show the model w000
    doors, runner = FakeDoors(clock=W000), FakeRunner()
    result = attempt(tmp_path, doors, runner, world="w001")
    assert result.labelled.label == "INFRA"
    assert "world: reset to w001, but the app reports w000" in result.labelled.reasons
    assert runner.spec is None, "no runner on the wrong world"
    assert doors.calls == ["health", "reset", "clock"]
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    read = next(e for e in read_events(log) if e["kind"] == "today")["data"]
    assert read["world"] == "w000" and read["error"].startswith("world: reset to w001")


def test_a_verifier_on_another_time_of_day_is_infra(tmp_path: Path) -> None:
    doors = FakeDoors(verifier_clock="2026-12-03T09:00:00")
    result = attempt(tmp_path, doors, FakeRunner())
    assert result.labelled.label == "INFRA"
    assert result.labelled.reasons == [
        "clock: run stamped 2026-12-03T10:00:00, verifier used 2026-12-03T09:00:00"
    ]


def test_a_log_without_a_stack_still_validates(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(), FakeRunner())
    assert "stack" not in read_events(result.dir / EVENTS_FILE)[0]["data"]
    assert validate(result.dir / EVENTS_FILE) == []


def test_the_log_holds_both_writers_in_one_order(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(), FakeRunner())
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    events = read_events(log)
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert [(e["source"], e["kind"]) for e in events] == [
        ("control", "attempt-start"),
        ("control", "health"),
        ("control", "reset"),
        ("control", "today"),
        ("control", "runner-start"),
        ("runner", "start"),
        ("harness", "content"),
        ("runner", "report"),
        ("control", "runner-exit"),
        ("control", "health"),
        ("control", "verify"),
        ("control", "label"),
    ]
    header = events[0]["data"]
    task = load_task("todo/001")
    assert header["task"] == {"id": "todo/001", "env": "todo", "hash": task.hash}
    assert header["env"]["name"] == "todo" and header["env"]["hash"].startswith("sha256:")
    assert header["model"] == REMOTE.as_spec()
    assert header["tools"] == list(task.tools) and header["doors"] == ["mcp"]
    assert header["image"] is None and header["imageId"] is None
    assert events[4]["data"]["how"] == "host"
    assert set(header["sims"]) == {"commit", "dirty"}
    assert set(header["harness"]) == {"commit", "dirty", "pinned"}
    assert events[4]["data"]["nextSeq"] == 5
    assert events[8]["data"] == {
        "exitCode": 0,
        "reason": None,
        "durationMs": 5,
        "lastSeq": 7,
        "cutOff": False,
    }
    assert events[-1]["data"] == {"label": "PASS", "reasons": []}
    assert TOKEN not in log.read_text()


def test_a_cut_off_runner_line_is_closed_and_reported_not_rewritten(tmp_path: Path) -> None:
    result = attempt(tmp_path, FakeDoors(), FakeRunner(cut_off=True))
    log = result.dir / EVENTS_FILE
    text = log.read_text()
    assert '{"v":1,"seq":99,"t":"2026-12-09T10:0\n' in text, "the cut line is kept as it was"
    exit_line = next(e for e in read_events(log) if e["kind"] == "runner-exit")
    assert exit_line["data"]["cutOff"] is True and exit_line["seq"] == 8
    assert validate(log) == []
    assert result.labelled.label == "PASS"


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
    assert spec["today"] == "2026-12-03" and spec["time"] == "10:00:00"
    assert spec["tools"] == list(task.tools)
    assert spec["run"] == {"defer": True, "maxToolRounds": 10}
    assert spec["mcp"] == {"name": "todo", "url": "http://localhost:8100/mcp"}
    assert spec["model"] == REMOTE.as_spec()
    assert spec["v"] == 4 and spec["log"] == {"nextSeq": 5}
    # on the host the runner sends to Bitdeer itself, with the key in its environment
    assert spec["modelUrl"] is None and runner.proxy is None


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


# --- the runner in a container (phase 2.5) ------------------------------------------------------

IN_CONTAINER = Placement("container", "sims-foundry-runner:abc-def", "sha256:0123")


def test_a_container_attempt_records_its_image_and_reaches_mcp_on_the_agent_network(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    result = attempt(tmp_path, FakeDoors(), runner, place=IN_CONTAINER)
    assert result.labelled.label == "PASS"
    assert runner.spec["mcp"] == {"name": "todo", "url": "http://mcp:8000/mcp"}
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    events = read_events(log)
    header = events[0]["data"]
    assert (header["image"], header["imageId"]) == ("sims-foundry-runner:abc-def", "sha256:0123")
    assert events[4]["data"] | {"timeoutS": 0} == {
        "how": "container",
        "image": "sims-foundry-runner:abc-def",
        "container": f"foundry-runner-{result.attempt_id}",
        "proxy": {"container": f"foundry-proxy-{result.attempt_id}"},
        "timeoutS": 0,
        "nextSeq": 5,
        "spec": "spec.json",
    }
    summary = json.loads((result.dir / "attempt.json").read_text())
    assert summary["image"] == "sims-foundry-runner:abc-def" and summary["imageId"] == "sha256:0123"
    assert summary["runner"]["how"] == "container"


def test_a_container_runner_gets_no_host_variables_and_no_model_key(tmp_path: Path) -> None:
    runner = FakeRunner()
    attempt(tmp_path, FakeDoors(), runner, place=IN_CONTAINER)
    # the container has its own PATH and HOME; the model proxy holds the key (2.6)
    assert set(runner.env) == {"QVAC_LLM_VERBOSITY"}
    assert TOKEN not in runner.env.values() and TOKEN not in runner.spec_text


def test_a_remote_model_in_a_container_goes_through_the_attempts_model_proxy(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    result = attempt(tmp_path, FakeDoors(), runner, place=IN_CONTAINER)
    proxy = f"foundry-proxy-{result.attempt_id}"
    assert runner.spec["modelUrl"] == f"http://{proxy}:8080/v1"
    # control gives the keys to the proxy, never to the runner or the spec
    assert runner.proxy is not None and set(runner.proxy) <= set(MODEL_KEYS)
    assert not any(value in runner.spec_text for value in runner.proxy.values())
    started = read_events(result.dir / EVENTS_FILE)[4]["data"]
    assert started["proxy"] == {"container": proxy}


def test_a_local_model_in_a_container_has_no_model_proxy(tmp_path: Path) -> None:
    runner = FakeRunner()
    local = ModelChoice(name="local", source="--model", entry={"type": "local", "id": "Qwen"})
    result = attempt(tmp_path, FakeDoors(), runner, choice=local, place=IN_CONTAINER)
    assert runner.spec["modelUrl"] is None and runner.proxy is None
    assert "proxy" not in read_events(result.dir / EVENTS_FILE)[4]["data"]


def test_runner_env_holds_the_model_key_only_for_a_remote_model(tmp_path: Path) -> None:
    sims_env = tmp_path / ".env"
    sims_env.write_text("BITDEER_API_KEY=key123\nSIMS_CONTROL_TOKEN=nope\n")
    remote = runner_env(REMOTE, environ=SHELL, sims_env=sims_env)
    assert remote["BITDEER_API_KEY"] == "key123" and "SIMS_CONTROL_TOKEN" not in remote
    local = ModelChoice(name="local", source="--model", entry={"type": "local", "id": "Qwen"})
    assert "BITDEER_API_KEY" not in runner_env(local, environ=SHELL, sims_env=sims_env)
    # in a container the key goes to the model proxy, not the runner
    in_container = runner_env(REMOTE, environ=SHELL, sims_env=sims_env, host=False)
    assert "BITDEER_API_KEY" not in in_container
    assert model_keys(REMOTE, sims_env) == {"BITDEER_API_KEY": "key123"}
    assert model_keys(local, sims_env) == {}


def test_an_env_down_before_the_start_is_infra_and_nothing_runs(tmp_path: Path) -> None:
    doors, runner = FakeDoors(health_before=DOWN), FakeRunner()
    result = attempt(tmp_path, doors, runner)
    assert (result.labelled.label, result.exit_code) == ("INFRA", 3)
    assert result.labelled.reasons[0].startswith("env unhealthy before start")
    assert doors.calls == ["health"], "no reset, no verify"
    assert runner.spec is None, "the runner never started"
    assert json.loads((result.dir / "attempt.json").read_text())["label"] == "INFRA"
    events = read_events(result.dir / EVENTS_FILE)
    assert [(e["source"], e["kind"]) for e in events] == [
        ("control", "attempt-start"),
        ("control", "health"),
        ("control", "label"),
    ]
    assert validate(result.dir / EVENTS_FILE) == []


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


def test_a_task_changed_during_the_attempt_is_infra(tmp_path: Path) -> None:
    # the hash taken at the start no longer matches the files: as if verifier.py was edited mid-run
    task = replace(load_task("todo/001"), hash="sha256:" + "0" * 64)
    doors = FakeDoors(passed=True)
    result = attempt(tmp_path / "runs", doors, FakeRunner(), task=task)
    assert (result.labelled.label, result.exit_code) == ("INFRA", 3)
    now = load_task("todo/001").hash.removeprefix("sha256:")[:12]
    reason = (
        f"task changed during the attempt: 000000000000 at start, {now} after verify "
        "(its verdict is not kept)"
    )
    assert result.labelled.reasons == [reason]
    assert doors.calls[-1] == "verify", "still judged, for debugging"
    summary = json.loads((result.dir / "attempt.json").read_text())
    assert summary["label"] == "INFRA" and summary["taskHash"] == task.hash
    assert summary["verdict"]["passed"] is True
    assert validate(result.dir / EVENTS_FILE) == []


def test_a_task_gone_during_the_attempt_is_infra(tmp_path: Path) -> None:
    empty = tmp_path / "gone"
    empty.mkdir()
    task = replace(load_task("todo/001"), dir=empty)
    result = attempt(tmp_path / "runs", FakeDoors(), FakeRunner(), task=task)
    assert result.labelled.label == "INFRA"
    assert result.labelled.reasons == [f"task check failed: {empty}: no task.yaml"]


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


# --- the harness version: warned about and recorded, never refused (phase 2.4) ---------------

PIN = "9f36786d0112cadec55547acebd60abe02460873"


def harness_at(monkeypatch: pytest.MonkeyPatch, *, commit: str | None, dirty: bool | None) -> None:
    """The harness checkout as git would see it, with SIMS pinning PIN."""
    real = git_pin
    monkeypatch.setattr(
        "foundry.attempt.git_pin",
        lambda d: {"commit": commit, "dirty": dirty} if d == HARNESS_DIR else real(d),
    )
    monkeypatch.setattr("foundry.attempt.harness_pin", lambda: PIN)


def harness_lines(said: list[str]) -> list[str]:
    return [line for line in said if line.startswith("! ") and "harness" in line]


def test_a_clean_pinned_harness_runs_without_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness_at(monkeypatch, commit=PIN, dirty=False)
    said: list[str] = []
    result = attempt(tmp_path, FakeDoors(), FakeRunner(), said=said)
    assert result.labelled.label == "PASS"
    assert harness_lines(said) == []
    header = read_events(result.dir / EVENTS_FILE)[0]["data"]
    assert header["harness"] == {"commit": PIN, "dirty": False, "pinned": PIN}


def test_a_dirty_harness_is_warned_about_and_recorded_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness_at(monkeypatch, commit=PIN, dirty=True)
    said: list[str] = []
    result = attempt(tmp_path, FakeDoors(), FakeRunner(), said=said)
    assert (result.labelled.label, result.exit_code) == ("PASS", 0)
    assert harness_lines(said) == ["! harness has local changes: a development run"]
    log = result.dir / EVENTS_FILE
    assert validate(log) == []
    assert read_events(log)[0]["data"]["harness"] == {"commit": PIN, "dirty": True, "pinned": PIN}


def test_a_harness_off_the_pin_is_warned_about_and_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = "0123456789abcdef0123456789abcdef01234567"
    harness_at(monkeypatch, commit=other, dirty=False)
    said: list[str] = []
    result = attempt(tmp_path, FakeDoors(), FakeRunner(), said=said)
    assert result.labelled.label == "PASS"
    assert harness_lines(said) == [
        "! harness at 0123456789ab, SIMS pins 9f36786d0112: a development run"
    ]
    header = read_events(result.dir / EVENTS_FILE)[0]["data"]
    assert (header["harness"]["commit"], header["harness"]["pinned"]) == (other, PIN)


def test_harness_warnings() -> None:
    assert harness_warnings({"commit": PIN, "dirty": False, "pinned": PIN}) == []
    assert harness_warnings({"commit": None, "dirty": None, "pinned": PIN}) == [
        "harness version unknown: git cannot read vendor/qvac-harness"
    ]
    assert harness_warnings({"commit": PIN, "dirty": False, "pinned": None}) == [
        "SIMS's pin of the harness is unknown"
    ]


def test_harness_pin_reads_the_submodule_entry() -> None:
    pin = harness_pin()
    assert pin is not None and re.fullmatch(r"[0-9a-f]{40}", pin)
