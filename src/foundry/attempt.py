"""One attempt at a task, as Foundry control runs it (`uv run foundry run <task>`).

    0. the stack, locked by the caller               (src/foundry/stacks.py: one attempt per stack)
    1. health, reset to the world, its clock         (control door and API; the token stays here)
       and the prompt's date slots filled from it    (src/sims/verify/dates.py)
    2. runs/<attempt>/spec.json                      (everything the runner needs, no secret)
    3. the runner (the model loop; appends its lines, report last): by default a container on the
       env's agent network (src/foundry/container.py), or `node foundry/runner/run.ts` with --host
    4. health, verify, the task check, label         (src/foundry/label.py; a task edited during
                                                      the attempt makes it INFRA)
    5. runs/<attempt>/attempt.json                   (the summary, built from the log), exit 0 / 2 / 3

Every step is a line in runs/<attempt>/events.jsonl (src/foundry/events.py): control writes the
opening lines, the runner appends its own, and control writes the closing ones after it exits.

The runner is started with an environment built from nothing: the harness's own QVAC_* settings
and, on the host only, PATH, HOME, the temp folder, LANG, TERM and, for a remote model, the Bitdeer
key. So the control token cannot reach it, even by inheritance.

In a container the runner holds no model key (phase 2.6): a remote model's requests go to the
attempt's model proxy (foundry/runner/model-proxy.ts, started by src/foundry/container.py), which
is given the key and adds it. The spec's `modelUrl` names the proxy; it is null on the host and for
a local model.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol, TypeVar

from dotenv import dotenv_values

from foundry.control import DEFAULT_WORLD, WORLD, EnvDoors, Health, WorldClock
from foundry.events import EVENTS_FILE, EventLog, read_events, runner_report, summary
from foundry.label import EXIT_CODE, Labelled, label
from foundry.models import ModelChoice
from foundry.provenance import HARNESS_DIR, env_hash, git_pin, harness_pin, harness_warnings
from foundry.task import ROOT, Task, task_hash
from sims.verify.dates import fill

SPEC_VERSION = 4
RUNNER_ENTRY = "foundry/runner/run.ts"
TODAY_SOURCE = "GET /meta/today"
DEFAULT_TIMEOUT_S = 1800.0
# copied from control's environment into a host runner's; nothing else is (a container has its own)
RUNNER_ENV_KEYS = ("PATH", "HOME", "TMPDIR", "LANG", "TERM")
RUNNER_ENV_PREFIX = "QVAC_"
# from SIMS/.env, for a remote model only: to the runner on the host, to the model proxy in a container
MODEL_KEYS = ("BITDEER_API_KEY", "BITDEER_BASE_URL")
# where the model proxy listens on the agent network (foundry/runner/model-proxy.ts PROXY_PORT)
PROXY_PORT = 8080

T = TypeVar("T")


class RunnerError(RuntimeError):
    """The runner cannot be started at all (the wrong node, no image, no Docker): nothing was touched."""


@dataclass(frozen=True)
class Placement:
    """Where the runner runs, for the log: on the host, or in a container from an image."""

    how: str  # "host" or "container"
    image: str | None = None
    image_id: str | None = None

    @property
    def in_container(self) -> bool:
        return self.how == "container"


HOST = Placement("host")


def container_name(attempt: str) -> str:
    """The runner container's name: one per attempt, so control can stop it by name."""
    return f"foundry-runner-{attempt}"


def proxy_name(attempt: str) -> str:
    """The model proxy container's name, and so its host name on the agent network: one per attempt."""
    return f"foundry-proxy-{attempt}"


def proxy_url(attempt: str) -> str:
    """The model proxy's base URL as the runner reaches it (spec.json's `modelUrl`)."""
    return f"http://{proxy_name(attempt)}:{PROXY_PORT}/v1"


@dataclass(frozen=True)
class RunnerExit:
    # None when it never exited by itself (timeout, Ctrl-C, could not start)
    exit_code: int | None
    # why it stopped early, as an infra reason; None for a normal exit
    reason: str | None
    duration_ms: int


class StartRunner(Protocol):
    """Starts the runner and waits for it.

    spec.json's path, the runner's environment, the timeout in seconds, and `proxy`: the model
    keys for the attempt's model proxy, given only for a remote model in a container.
    """

    def __call__(
        self,
        spec: Path,
        env: dict[str, str],
        timeout: float,
        *,
        proxy: dict[str, str] | None = None,
    ) -> RunnerExit: ...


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


def check_attempt_id(attempt: str, task: Task, out_root: Path = ROOT / "runs") -> str:
    """An id given from outside (a batch names its attempts, src/foundry/batch.py): the format of
    `attempt_id`, for this task, and no folder of that name yet. Else a RunnerError."""
    want = re.compile(
        r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z_"
        + re.escape(task.id.replace("/", "-"))
        + r"_[0-9a-f]{6}$"
    )
    if not want.match(attempt):
        raise RunnerError(f"attempt id {attempt!r} is not an id for {task.id}")
    if (out_root / attempt).exists():
        raise RunnerError(f"runs/{attempt}/ exists already")
    return attempt


def check_world(world: str, env: str, root: Path = ROOT) -> str:
    """A world of this env: a name like w007, and its file envs/<env>/worlds/<name>.sql.
    Else a RunnerError, before any stack is touched."""
    if not WORLD.match(world):
        raise RunnerError(f"world {world!r}: a world is named w and three digits, like w007")
    if not (root / "envs" / env / "worlds" / f"{world}.sql").is_file():
        raise RunnerError(f"world {world}: envs/{env}/worlds/{world}.sql does not exist")
    return world


def fill_prompt(prompt: str, today: str) -> str:
    """The prompt as the model reads it: each date slot ({+8d}) filled from the world's today.

    The log's first line keeps the prompt as written; this one goes to the runner and the `today`
    line. Verifiers and solutions resolve the same slots with the same code (src/sims/verify/dates.py).
    """
    return fill(prompt, date.fromisoformat(today))


def build_spec(
    *,
    attempt: str,
    task: Task,
    choice: ModelChoice,
    prompt: str,
    today: str,
    time: str,
    mcp_url: str,
    next_seq: int,
    model_url: str | None = None,
) -> dict[str, Any]:
    """The runner's input (foundry/runner/spec.ts). No secret goes in here.

    `prompt`: the task's prompt with its date slots filled from the world's today (`fill_prompt`).
    """
    return {
        "v": SPEC_VERSION,
        "attemptId": attempt,
        "task": {"id": task.id, "env": task.env, "hash": task.hash},
        "prompt": prompt,
        # the world's date and local time of day: the runner stamps the model's turn with them
        "today": today,
        "time": time,
        "model": choice.as_spec(),
        # the model proxy, for a remote model in a container; null: Bitdeer with the runner's own key
        "modelUrl": model_url,
        "mcp": {"name": task.env, "url": mcp_url},
        "tools": list(task.tools),
        "run": {"defer": task.run.defer, "maxToolRounds": task.run.max_tool_rounds},
        # the seq of the runner's first line in events.jsonl
        "log": {"nextSeq": next_seq},
    }


def runner_env(
    choice: ModelChoice,
    *,
    environ: dict[str, str] | None = None,
    sims_env: Path = ROOT / ".env",
    host: bool = True,
) -> dict[str, str]:
    """The runner's whole environment, built from nothing (module docstring).

    The model key only on the host: in a container the model proxy holds it (`model_keys`).
    """
    source = os.environ if environ is None else environ
    env = {key: source[key] for key in RUNNER_ENV_KEYS if key in source} if host else {}
    env.update({k: v for k, v in source.items() if k.startswith(RUNNER_ENV_PREFIX)})
    if host:
        env.update(model_keys(choice, sims_env))
    return env


def model_keys(choice: ModelChoice, sims_env: Path = ROOT / ".env") -> dict[str, str]:
    """The Bitdeer key (and base URL, when set) from SIMS/.env, for a remote model; else nothing."""
    if not (choice.remote and sims_env.is_file()):
        return {}
    values = dotenv_values(sims_env)
    return {key: value for key in MODEL_KEYS if (value := values.get(key))}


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


def start_node_runner(
    spec: Path, env: dict[str, str], timeout: float, *, proxy: dict[str, str] | None = None
) -> RunnerExit:
    """Runs the runner on this machine; its output goes straight to the terminal.

    No model proxy on the host (`proxy` is never given): the runner sends the key itself.
    """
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
    place: Placement = HOST,
    environ: dict[str, str] | None = None,
    out_root: Path = ROOT / "runs",
    timeout: float = DEFAULT_TIMEOUT_S,
    say: Callable[[str], None] | None = None,
    stack: dict[str, Any] | None = None,
    attempt: str | None = None,
    batch: dict[str, Any] | None = None,
    world: str = DEFAULT_WORLD,
) -> AttemptResult:
    """`stack`: which stack the doors lead to, for the log (`{name, own, project, envHash}`,
    src/foundry/stacks.py); the caller holds its lock for the whole attempt.

    `world`: the world the env is reset to (envs/<env>/worlds/<world>.sql); the app must then
    report that world, or the attempt is INFRA.

    `attempt`: the attempt's id, when the caller named it (a batch does, checked with
    `check_attempt_id`); else a new one. `batch`: `{id, n}` when the attempt is entry n of a batch.
    """
    # flushed, so control's lines and the runner's stay in order in a pipe or a log
    say = say or (lambda line: print(line, flush=True))
    attempt = attempt or attempt_id(task, datetime.now(UTC))
    folder = out_root / attempt
    folder.mkdir(parents=True)
    log = EventLog(folder / EVENTS_FILE)
    errors: list[str] = []

    def step(name: str, run: Callable[[], T]) -> T | None:
        """One stage; a failure is an infra reason and stops the attempt."""
        try:
            return run()
        except Exception as err:  # noqa: BLE001  # whatever stopped it is the reason
            errors.append(f"{name} failed: {err}")
            return None

    on = f"\nstack: {stack['name']}" if stack else ""
    on += f"\nbatch: {batch['id']} #{batch['n']}" if batch else ""
    on += f"\nworld: {world}"
    say(f"\n=== {task.id} ({_shown(choice)}) ===\nid: {attempt}{on}")
    header = _header(attempt, task, choice, place)
    if stack is not None:
        header["stack"] = stack
    if batch is not None:
        header["batch"] = batch
    header["world"] = world
    # never refused, only said and recorded: the header holds commit, dirty and the pin
    for warning in harness_warnings(header["harness"]):
        say(f"! {warning}")
    log.append("control", "attempt-start", header)

    post_health: Health | None = None
    verdict: dict[str, Any] | None = None
    clock: WorldClock | None = None
    report: dict[str, Any] | None = None
    prompt: str | None = None  # as the model reads it: date slots filled from the world's today

    pre_health = doors.health()
    log.append("control", "health", {"when": "before", **pre_health.as_json()})
    if pre_health.ok:
        reset = step("reset", lambda: doors.reset(world))
        log.append(
            "control",
            "reset",
            {"ok": True, "world": reset.get("world"), "now": reset.get("now")}
            if reset
            else {"ok": False, "error": errors[-1]},
        )
        if reset:
            clock = step("world clock", doors.world_clock)
            read: dict[str, Any] = {"today": None, "source": TODAY_SOURCE}
            if clock:
                read |= {"today": clock.today, "now": clock.now, "world": clock.world}
                if clock.world != world:
                    errors.append(f"world: reset to {world}, but the app reports {clock.world}")
                    clock = None  # the wrong world: no runner
            if clock:
                prompt = step("prompt", lambda: fill_prompt(task.prompt, clock.today))
                if prompt is None:
                    clock = None
                else:
                    read["prompt"] = prompt
            if not clock:
                read["error"] = errors[-1]
            log.append("control", "today", read)
    # after the reset: the prompt as the model reads it, or as written when it never gets that far
    say(f"user: {prompt or task.prompt}\n")
    if clock and prompt:
        spec_file = folder / "spec.json"
        # the runner's first line comes right after runner-start
        next_seq = log.next_seq + 1
        # in a container a remote model is reached through the attempt's model proxy, which holds the key
        proxied = place.in_container and choice.remote
        spec = build_spec(
            attempt=attempt,
            task=task,
            choice=choice,
            prompt=prompt,
            today=clock.today,
            time=clock.time,
            # the runner reaches mcp by its service name on the agent network, or by the host port
            mcp_url=doors.agent_mcp_url if place.in_container else doors.mcp_url,
            next_seq=next_seq,
            model_url=proxy_url(attempt) if proxied else None,
        )
        spec_file.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")
        started: dict[str, Any] = {
            "how": place.how,
            "timeoutS": timeout,
            "nextSeq": next_seq,
            "spec": spec_file.name,
        }
        if place.in_container:
            started |= {"image": place.image, "container": container_name(attempt)}
        if proxied:
            started["proxy"] = {"container": proxy_name(attempt)}
        log.append("control", "runner-start", started)
        env = runner_env(choice, environ=environ, host=not place.in_container)
        runner = start_runner(
            spec_file, env, timeout, proxy=model_keys(choice) if proxied else None
        )
        tail = log.resume()
        log.append(
            "control",
            "runner-exit",
            {
                "exitCode": runner.exit_code,
                "reason": runner.reason,
                "durationMs": runner.duration_ms,
                "lastSeq": tail.last_seq,
                "cutOff": tail.cut_off,
            },
        )
        if runner.reason:
            errors.append(runner.reason)
        report = runner_report(read_events(log.path))
        if report is None:
            errors.append(f"runner wrote no report (exit code {runner.exit_code})")
        elif runner.exit_code not in (0, None):
            errors.append(f"runner exited with code {runner.exit_code}")

        post_health = doors.health()
        log.append("control", "health", {"when": "after", **post_health.as_json()})
        # still judged when something went wrong, for debugging; the label says INFRA
        verdict = step("verify", lambda: doors.verify(task.id))
        log.append("control", "verify", {"verdict": verdict} if verdict else {"error": errors[-1]})
        # the env reads verifier.py afresh at every verify: a task edited since the start judged
        # this attempt with code its record does not name, so the verdict is not kept (INFRA)
        now = step("task check", lambda: task_hash(task.dir))
        if now is not None and now != task.hash:
            errors.append(
                f"task changed during the attempt: {_short_hash(task.hash)} at start, "
                f"{_short_hash(now)} after verify (its verdict is not kept)"
            )

    labelled = label(
        pre_health=pre_health,
        post_health=post_health,
        errors=errors,
        runner_reasons=[str(r) for r in (report or {}).get("infraReasons", [])],
        verdict=verdict,
        today=clock.today if clock else None,
        now=clock.now if clock else None,
    )
    log.append("control", "label", {"label": labelled.label, "reasons": labelled.reasons})

    attempt_json = summary(read_events(log.path))
    (folder / "attempt.json").write_text(
        json.dumps(attempt_json, indent=2) + "\n", encoding="utf-8"
    )
    _print_summary(say, attempt_json, folder)
    return AttemptResult(attempt, folder, labelled)


def _short_hash(digest: str) -> str:
    """`sha256:<hex>` as its first 12 hex digits."""
    return digest.removeprefix("sha256:")[:12]


def _header(attempt: str, task: Task, choice: ModelChoice, place: Placement) -> dict[str, Any]:
    """The log's first line: what ran, from which code, on what (foundry/schema/events.v1)."""
    return {
        "attemptId": attempt,
        "task": {"id": task.id, "env": task.env, "hash": task.hash},
        "env": {"name": task.env, "hash": env_hash(task.env)},
        "sims": git_pin(ROOT),
        # with the commit SIMS pins: a dirty or off-pin harness is a development run
        "harness": {**git_pin(HARNESS_DIR), "pinned": harness_pin()},
        # the runner image's tag and Docker's id for it; both null when the runner ran on the host
        "image": place.image,
        "imageId": place.image_id,
        "model": choice.as_spec(),
        "prompt": task.prompt,
        "doors": list(task.doors),
        "tools": list(task.tools),
        "run": {"defer": task.run.defer, "maxToolRounds": task.run.max_tool_rounds},
    }


def _shown(choice: ModelChoice) -> str:
    entry = choice.entry
    who = (
        f"{entry.get('id')} as {entry.get('student')}, {entry.get('ctxSize')} window"
        if choice.remote
        else str(entry.get("id"))
    )
    return who + (", from config/runner.json" if choice.source == "config" else ", --model")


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
    outcomes = summary["toolOutcomes"]
    say(
        f"{summary['toolCalls']} tool calls ({outcomes['tool_error']} tool errors, "
        f"{outcomes['infra']} infra), {(summary['durationMs'] or 0) / 1000:.1f} s"
    )
    model = summary["modelUsage"]
    if model:
        usage = model.get("usage") or {}
        say(
            f"{model.get('requests')} model requests: {usage.get('prompt')} prompt + "
            f"{usage.get('completion')} output tokens ({usage.get('reasoning')} thinking)"
        )
        if model.get("budgetHit"):
            say(f"  ! {model['budgetHit']}")
    say(f"written: {folder}/ ({summary['lines']} log lines)")
