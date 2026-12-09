"""One attempt at a task, as Foundry control runs it (`uv run foundry run <task>`).

    1. health, reset, the world's date               (control door and API; the token stays here)
    2. runs/<attempt>/spec.json                      (everything the runner needs, no secret)
    3. the runner: node foundry/runner/run.ts <spec> (the model loop; writes runner-report.json)
    4. health, verify, label                         (src/foundry/label.py)
    5. runs/<attempt>/attempt.json                   (the summary), and the exit code 0 / 2 / 3

The runner is started with an environment built from nothing: PATH, HOME, the temp folder, the
harness's own QVAC_* settings and, for a remote model, the Bitdeer key (until the model proxy, 2.6).
So the control token cannot reach it, even by inheritance.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TypeVar

from dotenv import dotenv_values

from foundry.control import EnvDoors, Health
from foundry.label import EXIT_CODE, Labelled, label
from foundry.models import ModelChoice
from foundry.task import ROOT, Task

SPEC_VERSION = 1
RUNNER_ENTRY = "foundry/runner/run.ts"
REPORT_FILE = "runner-report.json"
DEFAULT_TIMEOUT_S = 1800.0
# copied from control's environment into the runner's; nothing else is
RUNNER_ENV_KEYS = ("PATH", "HOME", "TMPDIR", "LANG", "TERM")
RUNNER_ENV_PREFIX = "QVAC_"
# from SIMS/.env, for a remote model only
MODEL_KEYS = ("BITDEER_API_KEY", "BITDEER_BASE_URL")

T = TypeVar("T")


class RunnerError(RuntimeError):
    """The runner cannot be started at all (no node, the wrong node): nothing was touched."""


@dataclass(frozen=True)
class RunnerExit:
    # None when it never exited by itself (timeout, Ctrl-C, could not start)
    exit_code: int | None
    # why it stopped early, as an infra reason; None for a normal exit
    reason: str | None
    duration_ms: int


# spec.json's path, the runner's environment, the timeout in seconds
StartRunner = Callable[[Path, dict[str, str], float], RunnerExit]


@dataclass(frozen=True)
class AttemptResult:
    attempt_id: str
    dir: Path
    labelled: Labelled

    @property
    def exit_code(self) -> int:
        return EXIT_CODE[self.labelled.label]


def attempt_id(task: Task, at: datetime) -> str:
    """`<UTC time>_<env>-<id>_<6 hex>`: sorts by time; the random part keeps parallel attempts apart."""
    stamp = at.astimezone(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    return f"{stamp}_{task.id.replace('/', '-')}_{secrets.token_hex(3)}"


def build_spec(
    *, attempt: str, task: Task, choice: ModelChoice, today: str, mcp_url: str
) -> dict[str, Any]:
    """The runner's input (foundry/runner/spec.ts). No secret goes in here."""
    return {
        "v": SPEC_VERSION,
        "attemptId": attempt,
        "task": {"id": task.id, "env": task.env, "hash": task.hash},
        "prompt": task.prompt,
        "today": today,
        "model": choice.as_spec(),
        "mcp": {"name": task.env, "url": mcp_url},
        "tools": list(task.tools),
        "run": {"defer": task.run.defer, "maxToolRounds": task.run.max_tool_rounds},
    }


def runner_env(
    choice: ModelChoice,
    *,
    environ: dict[str, str] | None = None,
    sims_env: Path = ROOT / ".env",
) -> dict[str, str]:
    """The runner's whole environment, built from nothing (module docstring)."""
    source = os.environ if environ is None else environ
    env = {key: source[key] for key in RUNNER_ENV_KEYS if key in source}
    env.update({k: v for k, v in source.items() if k.startswith(RUNNER_ENV_PREFIX)})
    if choice.remote and sims_env.is_file():
        values = dotenv_values(sims_env)
        env.update({key: values[key] for key in MODEL_KEYS if values.get(key)})
    return env


def check_node(root: Path = ROOT) -> str:
    """The node on PATH must be the one in .nvmrc, as the runner's tests ran on it."""
    want = (root / ".nvmrc").read_text(encoding="utf-8").strip().lstrip("v")
    try:
        have = subprocess.run(
            ["node", "--version"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as err:
        raise RunnerError(f"cannot run node: {err} (run `nvm use` in SIMS first)") from err
    if have.lstrip("v") != want:
        raise RunnerError(f"node {have} is on PATH, .nvmrc wants v{want} (run `nvm use` first)")
    return have


def start_node_runner(spec: Path, env: dict[str, str], timeout: float) -> RunnerExit:
    """Runs the runner on this machine; its output goes straight to the terminal."""
    started = time.monotonic()

    def done(code: int | None, reason: str | None) -> RunnerExit:
        return RunnerExit(code, reason, int((time.monotonic() - started) * 1000))

    try:
        # subprocess.run kills the runner on a timeout or Ctrl-C before passing it on
        proc = subprocess.run(
            ["node", RUNNER_ENTRY, str(spec)], check=False, cwd=ROOT, env=env, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return done(None, f"runner timed out after {timeout:.0f} s and was stopped")
    except KeyboardInterrupt:
        return done(None, "runner stopped by Ctrl-C")
    except OSError as err:
        return done(None, f"runner did not start: {err}")
    return done(proc.returncode, None)


def run_attempt(
    task: Task,
    choice: ModelChoice,
    doors: EnvDoors,
    *,
    start_runner: StartRunner = start_node_runner,
    environ: dict[str, str] | None = None,
    out_root: Path = ROOT / "runs",
    timeout: float = DEFAULT_TIMEOUT_S,
    say: Callable[[str], None] | None = None,
) -> AttemptResult:
    # flushed, so control's lines and the runner's stay in order in a pipe or a log
    say = say or (lambda line: print(line, flush=True))
    started = datetime.now(UTC)
    clock_start = time.monotonic()
    attempt = attempt_id(task, started)
    folder = out_root / attempt
    folder.mkdir(parents=True)
    errors: list[str] = []

    def step(name: str, run: Callable[[], T]) -> T | None:
        """One stage; a failure is an infra reason and stops the attempt."""
        try:
            return run()
        except Exception as err:  # noqa: BLE001  # whatever stopped it is the reason
            errors.append(f"{name} failed: {err}")
            return None

    say(f"\n=== {task.id} ({_shown(choice)}) ===\nid: {attempt}\nuser: {task.prompt}\n")

    post_health: Health | None = None
    verdict: dict[str, Any] | None = None
    today: str | None = None
    report: dict[str, Any] | None = None
    runner: RunnerExit | None = None

    pre_health = doors.health()
    if pre_health.ok and step("reset", lambda: doors.reset() or True):
        today = step("world today", doors.world_today)
        if today:
            spec_file = folder / "spec.json"
            spec = build_spec(
                attempt=attempt, task=task, choice=choice, today=today, mcp_url=doors.mcp_url
            )
            spec_file.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
            runner = start_runner(spec_file, runner_env(choice, environ=environ), timeout)
            if runner.reason:
                errors.append(runner.reason)
            report = _read_report(folder)
            if report is None:
                errors.append(f"runner wrote no report (exit code {runner.exit_code})")
            elif runner.exit_code not in (0, None):
                errors.append(f"runner exited with code {runner.exit_code}")

            post_health = doors.health()
            # still judged when something went wrong, for debugging; the label says INFRA
            verdict = step("verify", lambda: doors.verify(task.id))

    runner_reasons = [str(r) for r in (report or {}).get("infraReasons", [])]
    labelled = label(
        pre_health=pre_health,
        post_health=post_health,
        errors=errors,
        runner_reasons=runner_reasons,
        verdict=verdict,
        today=today,
    )

    summary = _attempt_json(
        attempt=attempt,
        task=task,
        choice=choice,
        today=today,
        started=started,
        duration_ms=int((time.monotonic() - clock_start) * 1000),
        labelled=labelled,
        verdict=verdict,
        health=(pre_health, post_health),
        runner=runner,
        report=report,
    )
    (folder / "attempt.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    _print_summary(say, summary, folder)
    return AttemptResult(attempt, folder, labelled)


def _read_report(folder: Path) -> dict[str, Any] | None:
    try:
        report = json.loads((folder / REPORT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(report, dict) or not isinstance(report.get("infraReasons"), list):
        return None
    return report


def _shown(choice: ModelChoice) -> str:
    entry = choice.entry
    who = (
        f"{entry.get('id')} as {entry.get('student')}, {entry.get('ctxSize')} window"
        if choice.remote
        else str(entry.get("id"))
    )
    return who + (", from config/runner.json" if choice.source == "config" else ", --model")


def _attempt_json(
    *,
    attempt: str,
    task: Task,
    choice: ModelChoice,
    today: str | None,
    started: datetime,
    duration_ms: int,
    labelled: Labelled,
    verdict: dict[str, Any] | None,
    health: tuple[Health, Health | None],
    runner: RunnerExit | None,
    report: dict[str, Any] | None,
) -> dict[str, Any]:
    entry = choice.entry
    r = report or {}
    clock = r.get("clock")
    return {
        "attemptId": attempt,
        "task": task.id,
        # sha256 over task.yaml and verifier.py (src/foundry/task.py)
        "taskHash": task.hash,
        # the harness catalogue model the run was shaped for
        "model": entry.get("student") if choice.remote else entry.get("id"),
        # which entry of config/runner.json ran, and whether --model chose it
        "modelChoice": {"name": choice.name, "type": entry.get("type"), "source": choice.source},
        # the remote model that answered, at the window it simulated; null when it ran locally
        "remote": (
            {"name": choice.name, "remoteId": entry.get("id"), "ctxSize": entry.get("ctxSize")}
            if choice.remote
            else None
        ),
        "prompt": task.prompt,
        # the date the user turn was stamped with: the env's today, never the machine's clock
        "clock": (
            {
                "today": today,
                "stampedAt": clock.get("stampedAt") if isinstance(clock, dict) else None,
                "source": "GET /meta/today",
            }
            if today
            else None
        ),
        "defer": task.run.defer,
        "maxToolRounds": task.run.max_tool_rounds,
        # which tool definitions the model saw: the full list is in bridge.tools
        "toolsHash": r.get("toolsHash"),
        "harness": r.get("harness"),
        "startedAt": started.isoformat().replace("+00:00", "Z"),
        "durationMs": duration_ms,
        "label": labelled.label,
        "reasons": labelled.reasons,
        "verdict": verdict,
        "health": {
            "before": health[0].as_json(),
            "after": health[1].as_json() if health[1] else None,
        },
        "toolCalls": r.get("toolCalls", 0),
        # the runner's input, and what it reported (infra reasons, bridge and model reports)
        "spec": "spec.json" if runner else None,
        "runner": (
            {
                "exitCode": runner.exit_code,
                "durationMs": runner.duration_ms,
                "report": REPORT_FILE if report else None,
            }
            if runner
            else None
        ),
        # one line per HTTP exchange; an exchange's `seq` in bridge.setup / bridge.calls finds its line
        "wire": r.get("wire"),
        "bridge": r.get("bridge"),
        # one line per model request, in order
        "modelLog": r.get("modelLog"),
        "modelReport": r.get("modelReport"),
    }


def _print_summary(say: Callable[[str], None], summary: dict[str, Any], folder: Path) -> None:
    verdict = summary["verdict"]
    if verdict:
        details = json.dumps(verdict.get("details", {}))
        say(f"\n\nverifier: {'PASS' if verdict['passed'] else 'FAIL'}  {details[:300]}")
        for reason in verdict.get("reasons", []):
            say(f"  - {reason}")
        for warning in verdict.get("warnings", []):
            say(f"  ! warning: {warning}")

    say(f"\nattempt: {summary['label']}")
    for reason in summary["reasons"]:
        say(f"  ! {reason}")
    outcomes = [c.get("outcome") for c in (summary["bridge"] or {}).get("calls", [])]
    say(
        f"{summary['toolCalls']} tool calls ({outcomes.count('tool_error')} tool errors, "
        f"{outcomes.count('infra')} infra), {summary['durationMs'] / 1000:.1f} s"
    )
    model = summary["modelReport"]
    if model:
        usage = model.get("usage", {})
        say(
            f"{model.get('requests')} model requests: {usage.get('prompt')} prompt + "
            f"{usage.get('completion')} output tokens ({usage.get('reasoning')} thinking)"
        )
        if model.get("budgetHit"):
            say(f"  ! {model['budgetHit']}")
    say(f"written: {folder}/")
