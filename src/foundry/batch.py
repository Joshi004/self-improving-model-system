"""Batches: tasks × models × K attempts over a pool of stacks, in parallel (phase 3.2).

    uv run foundry batch run --tasks <ids|patterns> --models <names> -k K [--parallel N]
                             [--timeout S] [--dry-run] [--yes]
    uv run foundry batch resume <batch|latest> [--yes]
    uv run foundry report <batch|latest>      # pass rates (src/foundry/report.py), also printed at the end
    uv run foundry sample <batch|latest>      # attempts to read by hand, in batches/<batch>/review.md

The plan is every (task, model) pair K times, rep by rep: all pairs once, then all of them again, so
a batch stopped early still covers every pair. `--tasks` takes task ids and shell-style patterns
(`todo/*`, `todo/00[1-5]`).

Worlds (3.4d): a task runs only on the worlds its gate found usable (tasks/<env>/<id>/worlds.json,
src/foundry/gates.py); the plan refuses a task whose worlds.json is missing, out of date or flagged.
Each (task, rep) gets one of those worlds, picked by `pick_world` from the batch's world seed
(`--world-seed`, recorded; default 0), so every model at one rep runs on the same world, and two
batches with the same seed (a quick batch's glm-5.3 × 5 and glm-5.3-flash × 3) line up. Each entry
records its world, the traps that world has and whether the task is already done there (`alreadyDone`:
the untouched world PASSes, so the right answer is to change nothing); a retry keeps all three.

Each attempt is a child `foundry run <task> --model M --stack S --batch <batch>:<n> --attempt-id
<id> --world W (--image <tag> | --host)`: the single-attempt path, with its lock, labels, files and its Ctrl-C
and timeout handling. The batch only plans, schedules and records. It names each attempt's id
before starting it, so it always knows which runs/<attempt>/ belongs to which entry. A child's
terminal output goes to batches/<batch>/console/<n>.log.

At most `--parallel` attempts run at once, counted over every env (D4, default 4); each env gets that
many stacks or fewer, as many as its share of the plan can use. Never two attempts on one stack, and
at most one local model's attempt at a time: local models run on this machine (`--host`). The runner
image is built once, before the first attempt, and every container attempt uses it.

The child's exit code drives the batch: 0 PASS and 2 FAIL are results; 3 INFRA is retried once as a
new entry, and both are kept (D5); 4 means its stack was busy (another run took it), so the entry
waits for another stack; 1 means the setup is broken (Docker, a stale stack, the image), so no more
attempts start.

batches/<batch>/batch.json holds what was asked, where the code came from, and every entry: its state
(pending, running, done), stack, attempt id and label. It is rewritten whole after every change
(a temporary file, then a rename), so it is never half-written. batches/<batch>/batch.lock keeps two
processes off one batch.

Stopping: Ctrl-C once starts no new attempts and lets the running ones finish; twice (or SIGTERM)
stops them: each child removes its runner and labels its attempt INFRA. Those entries get a new
pending entry that does not use up the retry, and `foundry batch resume` runs what is left. A
child that outlives a killed batch is watched by its pid on resume.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import secrets
import shlex
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, Protocol, Self

from foundry import container, gates, report, stacks
from foundry.attempt import DEFAULT_TIMEOUT_S, RunnerError, attempt_id, check_node
from foundry.models import ModelChoiceError, choose_model
from foundry.provenance import HARNESS_DIR, env_hash, git_pin, harness_pin, harness_warnings
from foundry.task import ROOT, Task, TaskError, load_task, task_ids
from foundry.task import match_tasks as task_match

BATCHES = "batches"
RUNS = "runs"
BATCH_FILE = "batch.json"
LOCK_FILE = "batch.lock"
CONSOLE = "console"
BATCH_ID = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z_[0-9a-f]{6}$")
RECORD_VERSION = 1
# D4: attempts at once, over every env; the 3.7 pilot sets the real number
DEFAULT_PARALLEL = 4
# D5: an INFRA attempt is tried again once
RETRIES = 1
# a child still running this long after its own timeout gets SIGTERM, and SIGKILL after KILL_AFTER_S
GRACE_S = 300.0
KILL_AFTER_S = 30.0
POLL_S = 0.2
# the batch's own exit codes: 0 every entry done, 1 not started or the setup broke, 130 stopped
STOPPED_EXIT = 130
# exit codes of `foundry run` (src/foundry/cli.py)
NOT_STARTED_EXIT = 1
LABELS = ("PASS", "FAIL", "INFRA")


class BatchError(RuntimeError):
    """A batch that cannot be planned, started or resumed as asked; nothing ran."""


# --- names ----------------------------------------------------------------------------------------


def new_batch_id(at: datetime | None = None) -> str:
    """`<UTC time>_<6 hex>`: sorts by time, like attempt ids."""
    stamp = (at or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
    return f"{stamp}_{secrets.token_hex(3)}"


def parse_ref(text: str) -> dict[str, Any]:
    """`foundry run --batch <batch>:<n>` → `{id, n}`, as the attempt's log records it."""
    batch_id, _, n = text.rpartition(":")
    if not BATCH_ID.match(batch_id) or not n.isdigit() or int(n) < 1:
        raise BatchError(f"--batch {text!r}: expected <batch id>:<entry number>")
    return {"id": batch_id, "n": int(n)}


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


# --- the plan -------------------------------------------------------------------------------------


def match_tasks(patterns: list[str], known: list[str]) -> list[str]:
    """task.match_tasks, its refusal named after --tasks."""
    try:
        return task_match(patterns, known)
    except TaskError as err:
        raise BatchError(f"--tasks {err}") from err


@dataclass(frozen=True)
class PlanTask:
    id: str
    env: str
    hash: str
    # the usable worlds and their traps, from the task's worlds.json; None: on w000 (tests only)
    worlds: gates.PlanWorlds | None = None

    @classmethod
    def of(cls, task: Task, worlds: gates.PlanWorlds | None = None) -> Self:
        return cls(task.id, task.env, task.hash, worlds)


def pick_world(seed: int, task_id: str, usable: tuple[str, ...], rep: int) -> str:
    """The world of a task's rep: its usable worlds in an order fixed by the seed and the task (sha256,
    so no Python version changes it), the rep-th one, round again after the last. The same for every
    model and every batch with this seed; distinct worlds while K is at most the usable count."""
    order = sorted(
        usable, key=lambda w: hashlib.sha256(f"{seed}:{task_id}:{w}".encode()).hexdigest()
    )
    return order[(rep - 1) % len(order)]


@dataclass(frozen=True)
class PlanModel:
    name: str
    # local models run on this machine (`foundry run --host`), one at a time
    local: bool


def new_entry(
    n: int,
    task: PlanTask | dict[str, Any],
    model: PlanModel | dict[str, Any],
    rep: int,
    *,
    slot: int | None = None,
    retry_of: int | None = None,
    because: str | None = None,
    world: str | None = None,
    traps: list[str] | None = None,
    already_done: bool | None = None,
) -> dict[str, Any]:
    """A pending entry. From an entry dict (a retry), its task, model, world, traps and alreadyDone
    are kept."""
    t = task if isinstance(task, dict) else {"task": task.id, "env": task.env}
    m = model if isinstance(model, dict) else {"model": model.name, "local": model.local}
    return {
        "n": n,
        "task": t["task"],
        "env": t["env"],
        "model": m["model"],
        "local": m["local"],
        "rep": rep,
        # the world the attempt resets to (None: w000, a batch from before 3.4d) and the traps the
        # task's gate found on it, for 3.7's split of pass rates over worlds with and without them
        "world": world if world is not None else t.get("world"),
        "traps": traps if traps is not None else t.get("traps"),
        # the untouched world already PASSes: nothing to do (None: no worlds, as for world)
        "alreadyDone": already_done if already_done is not None else t.get("alreadyDone"),
        # the first entry of its line of retries: retries are counted per slot
        "slot": slot or n,
        "retryOf": retry_of,
        # why this entry retries another: INFRA, lost, or stopped (by Ctrl-C twice: not counted)
        "because": because,
        "state": "pending",
        "attemptId": None,
        "stack": None,
        "pid": None,
        "startedAt": None,
        "endedAt": None,
        "exitCode": None,
        "label": None,
        "retried": False,
        "error": None,
    }


def plan_entries(
    tasks: list[PlanTask], models: list[PlanModel], k: int, seed: int = 0
) -> list[dict[str, Any]]:
    """Every (task, model) pair K times, rep by rep; each (task, rep) on one world (pick_world)."""
    entries: list[dict[str, Any]] = []
    for rep in range(1, k + 1):
        for task in tasks:
            world, traps, done = None, None, None
            if task.worlds is not None:
                world = pick_world(seed, task.id, task.worlds.usable, rep)
                traps = list(task.worlds.traps.get(world, ()))
                done = world in task.worlds.already_done
            for model in models:
                entries.append(
                    new_entry(
                        len(entries) + 1,
                        task,
                        model,
                        rep,
                        world=world,
                        traps=traps,
                        already_done=done,
                    )
                )
    return entries


def stack_counts(entries: list[dict[str, Any]], parallel: int) -> dict[str, int]:
    """Stacks per env: as many as attempts can run at once, never more than the env has entries."""
    counts: dict[str, int] = {}
    for e in entries:
        if e["state"] != "done":
            counts[e["env"]] = counts.get(e["env"], 0) + 1
    return {env: min(parallel, n) for env, n in sorted(counts.items())}


# --- the record -----------------------------------------------------------------------------------


@dataclass
class Record:
    """batches/<batch>/batch.json and its folder."""

    folder: Path
    data: dict[str, Any]
    _lock: IO[str] | None = field(default=None, repr=False)

    @property
    def id(self) -> str:
        return str(self.data["id"])

    @property
    def entries(self) -> list[dict[str, Any]]:
        return self.data["attempts"]

    @property
    def path(self) -> Path:
        return self.folder / BATCH_FILE

    def console(self, n: int) -> Path:
        return self.folder / CONSOLE / f"{n}.log"

    def save(self) -> None:
        """Written whole to a temporary file, then renamed: a reader never sees half a file."""
        tmp = self.folder / f"{BATCH_FILE}.tmp"
        tmp.write_text(json.dumps(self.data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def lock(self) -> Self:
        file = (self.folder / LOCK_FILE).open("a+")
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.close()
            raise BatchError(f"batch {self.id} is in use by another foundry batch") from None
        self._lock = file
        return self

    def unlock(self) -> None:
        if self._lock is not None:
            fcntl.flock(self._lock, fcntl.LOCK_UN)
            self._lock.close()
            self._lock = None

    @classmethod
    def create(cls, home: Path, data: dict[str, Any]) -> Self:
        folder = home / BATCHES / str(data["id"])
        (folder / CONSOLE).mkdir(parents=True)
        record = cls(folder, data)
        record.save()
        return record

    @classmethod
    def load(cls, ref: str, home: Path = ROOT) -> Self:
        """A batch by id, or `latest`."""
        root = home / BATCHES
        if ref == "latest":
            found = (
                sorted(
                    p.name
                    for p in root.glob("*")
                    if BATCH_ID.match(p.name) and (p / BATCH_FILE).is_file()
                )
                if root.is_dir()
                else []
            )
            if not found:
                raise BatchError("no batch yet under batches/")
            ref = found[-1]
        path = root / ref / BATCH_FILE
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise BatchError(f"no batch {ref!r} (batches/{ref}/{BATCH_FILE} not found)") from None
        except ValueError as err:
            raise BatchError(f"batches/{ref}/{BATCH_FILE}: {err}") from err
        return cls(root / ref, data)


def read_summary(runs: Path, attempt: str | None) -> dict[str, Any] | None:
    """runs/<attempt>/attempt.json, or None when the attempt wrote none."""
    if not attempt:
        return None
    try:
        return json.loads((runs / attempt / "attempt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# --- children -------------------------------------------------------------------------------------


class Child(Protocol):
    """What the scheduler needs of a child: subprocess.Popen, or an orphan watched by its pid."""

    pid: int

    def poll(self) -> int | None: ...

    def send_signal(self, sig: int) -> None: ...

    def kill(self) -> None: ...


class Orphan:
    """A child that a killed batch left running: not this process's child, so watched by its pid.

    Its exit code is unknown: poll() gives -1 once it is gone, and the entry is judged by its files.
    """

    def __init__(self, pid: int | None) -> None:
        # never 0 or less: os.kill(0, …) would reach this process's own group
        self.pid = pid if pid and pid > 0 else -1
        self.returncode: int | None = None if self.pid > 0 else -1

    def poll(self) -> int | None:
        if self.returncode is None:
            try:
                os.kill(self.pid, 0)
            except ProcessLookupError:
                self.returncode = -1
            except PermissionError:
                pass  # alive, someone else's
        return self.returncode

    def send_signal(self, sig: int) -> None:
        if self.pid > 0 and self.poll() is None:
            try:
                os.kill(self.pid, sig)
            except ProcessLookupError:
                pass

    def kill(self) -> None:
        self.send_signal(signal.SIGKILL)


def still_ours(pid: int | None, attempt: str | None) -> bool:
    """Whether the process with this pid is still the `foundry run` of this attempt (a pid can be
    reused once its process is gone)."""
    if not (pid and pid > 0 and attempt):
        return False
    proc = subprocess.run(
        ["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, check=False
    )
    return proc.returncode == 0 and f"--attempt-id {attempt}" in proc.stdout


def child_command(record: Record, entry: dict[str, Any], stack: stacks.Stack) -> list[str]:
    """The `foundry run` that makes one entry's attempt."""
    command = [
        sys.executable,
        "-m",
        "foundry",
        "run",
        entry["task"],
        "--model",
        entry["model"],
        "--stack",
        stack.name,
        "--timeout",
        str(record.data["timeoutS"]),
        "--batch",
        f"{record.id}:{entry['n']}",
        "--attempt-id",
        str(entry["attemptId"]),
    ]
    if entry.get("world"):
        command += ["--world", str(entry["world"])]
    if entry["local"]:
        return [*command, "--host"]
    return [*command, "--image", str(record.data["image"]["tag"])]


def spawn(command: list[str], console: Path, cwd: Path = ROOT) -> Child:
    """Starts a child in its own session, so the terminal's Ctrl-C reaches only the batch; its
    output goes to its console log, after the command line."""
    with console.open("w", encoding="utf-8") as out:
        out.write(f"$ {shlex.join(command)}\n")
        out.flush()
        return subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )


CommandFor = Callable[[Record, dict[str, Any], stacks.Stack], list[str]]


# --- the scheduler --------------------------------------------------------------------------------


@dataclass
class Running:
    entry: dict[str, Any]
    stack: stacks.Stack
    child: Child
    started: float
    termed_at: float | None = None
    killed: bool = False


@dataclass
class Scheduler:
    """Runs a record's pending entries over the stacks, `parallel` at a time (module docstring)."""

    record: Record
    pools: dict[str, list[stacks.Stack]]
    home: Path = ROOT
    command: CommandFor = child_command
    say: Callable[[str], None] = field(default=lambda line: print(line, flush=True))
    grace_s: float = GRACE_S
    kill_after_s: float = KILL_AFTER_S
    poll_s: float = POLL_S
    running: dict[str, Running] = field(default_factory=dict)
    stops: int = 0
    broken: str | None = None
    _stops_said: int = 0
    _waiting_said: bool = False

    @property
    def runs(self) -> Path:
        return self.home / RUNS

    @property
    def parallel(self) -> int:
        return int(self.record.data["parallel"])

    # stopping, from a signal handler or a test: only flags, acted on by the loop
    def request_stop(self, level: int | None = None) -> None:
        self.stops = max(self.stops + 1, level or 0)

    def adopt(self, entry: dict[str, Any], child: Child) -> None:
        """Watch a child this process did not start (resume after the batch was killed)."""
        stack = stacks.Stack(entry["env"], entry["stack"])
        self.running[stack.name] = Running(entry, stack, child, time.monotonic())

    def drive(self) -> int:
        """Until every entry is done, or stopped; the batch's exit code."""
        handlers = self._install_signals()
        try:
            while True:
                self._reap()
                self._act_on_stops()
                if not self.stops and not self.broken:
                    self._launch()
                pending = any(e["state"] == "pending" for e in self.record.entries)
                if not self.running and (self.stops or self.broken or not pending):
                    break
                time.sleep(self.poll_s)
        finally:
            self._restore_signals(handlers)
        if self.broken:
            self.record.data["stopped"] = f"setup broken: {self.broken}"
        elif self.stops:
            self.record.data["stopped"] = "stopped by Ctrl-C"
        else:
            self.record.data["stopped"] = None
        self.record.data["endedAt"] = _now()
        self.record.save()
        if self.broken:
            return NOT_STARTED_EXIT
        return STOPPED_EXIT if self.stops else 0

    # --- signals

    def _install_signals(self) -> dict[int, Any]:
        if threading.current_thread() is not threading.main_thread():
            return {}

        def on_int(_signum: int, _frame: Any) -> None:
            self.request_stop()

        def on_term(_signum: int, _frame: Any) -> None:
            self.request_stop(2)

        return {
            signal.SIGINT: signal.signal(signal.SIGINT, on_int),
            signal.SIGTERM: signal.signal(signal.SIGTERM, on_term),
        }

    @staticmethod
    def _restore_signals(handlers: dict[int, Any]) -> None:
        for sig, before in handlers.items():
            signal.signal(sig, before)

    def _act_on_stops(self) -> None:
        if self.stops == self._stops_said:
            return
        if self.stops >= 1 and self._stops_said < 1:
            self.say(
                f"\n! stopping: no new attempts; {len(self.running)} running will finish "
                "(Ctrl-C again stops them)"
            )
        if self.stops >= 2 and self._stops_said < 2:
            self.say(f"! stopping the {len(self.running)} running attempts (they end INFRA)")
            for run in self.running.values():
                run.child.send_signal(signal.SIGTERM)
                run.termed_at = time.monotonic()
        if self.stops >= 3 and self._stops_said < 3:
            self.say("! killing them (a killed run's containers are removed by the next run)")
            for run in self.running.values():
                run.child.kill()
                run.killed = True
        self._stops_said = self.stops

    # --- launching

    def _launch(self) -> None:
        free = {
            env: [
                s for s in pool if s.name not in self.running and not stacks.is_busy(s, self.home)
            ]
            for env, pool in self.pools.items()
        }
        while len(self.running) < self.parallel:
            local_busy = any(r.entry["local"] for r in self.running.values())
            entry = next(
                (
                    e
                    for e in self.record.entries
                    if e["state"] == "pending"
                    and free.get(e["env"])
                    and not (e["local"] and local_busy)
                ),
                None,
            )
            if entry is None:
                break
            self._start(entry, free[entry["env"]].pop(0))
        pending = [e for e in self.record.entries if e["state"] == "pending"]
        if pending and not self.running:
            if not self._waiting_said:
                envs = sorted({e["env"] for e in pending})
                self.say(f"! waiting: every stack of {', '.join(envs)} is busy with another run")
                self._waiting_said = True
        else:
            self._waiting_said = False

    def _start(self, entry: dict[str, Any], stack: stacks.Stack) -> None:
        task = _TaskName(entry["task"])
        entry.update(
            state="running",
            attemptId=attempt_id(task, datetime.now(UTC)),  # type: ignore[arg-type]
            stack=stack.name,
            startedAt=_now(),
            endedAt=None,
            exitCode=None,
            error=None,
        )
        try:
            child = spawn(self.command(self.record, entry, stack), self.record.console(entry["n"]))
        except OSError as err:
            entry.update(state="pending", attemptId=None, stack=None, startedAt=None)
            self.broken = f"cannot start foundry run: {err}"
            self.record.save()
            return
        entry["pid"] = child.pid
        self.running[stack.name] = Running(entry, stack, child, time.monotonic())
        self.record.save()

    # --- finishing

    def _reap(self) -> None:
        now = time.monotonic()
        for name, run in list(self.running.items()):
            code = run.child.poll()
            if code is None:
                self._watch(run, now)
                continue
            del self.running[name]
            self._finish(run, code)

    def _watch(self, run: Running, now: float) -> None:
        """A child hung past its own timeout: SIGTERM, then SIGKILL."""
        limit = float(self.record.data["timeoutS"]) + self.grace_s
        if run.termed_at is None and now - run.started > limit:
            self.say(
                f"! {run.entry['task']} #{run.entry['n']} on {run.stack.name}: still running "
                f"{limit:.0f} s after its start: stopping it"
            )
            run.child.send_signal(signal.SIGTERM)
            run.termed_at = now
            run.entry["error"] = f"stopped by the batch after {limit:.0f} s"
        elif (
            run.termed_at is not None and not run.killed and now - run.termed_at > self.kill_after_s
        ):
            run.child.kill()
            run.killed = True

    def _finish(self, run: Running, code: int) -> None:
        e = run.entry
        # an orphan's exit code is unknown (module docstring): its files say what happened
        e.update(endedAt=_now(), pid=None, exitCode=None if isinstance(run.child, Orphan) else code)
        summary = read_summary(self.runs, e["attemptId"])
        made = bool(e["attemptId"]) and (self.runs / e["attemptId"]).is_dir()
        if summary is None and not made:
            # no attempt was made: the entry goes back to the queue
            why = _console_tail(self.record.console(e["n"]))
            if code == stacks.BUSY_EXIT:
                self.say(
                    f"! {run.stack.name} was busy with another run: {e['task']} #{e['n']} waits"
                )
            elif code == NOT_STARTED_EXIT:
                self.broken = f"{e['task']} on {run.stack.name}: {why}"
                self.say(
                    f"! {e['task']} #{e['n']} on {run.stack.name} could not start: {why}\n"
                    f"  no new attempts start (console: {self.record.console(e['n'])})"
                )
            e.update(state="pending", attemptId=None, stack=None, startedAt=None, error=why)
            self.record.save()
            return
        e["state"] = "done"
        if summary is None:
            e["label"] = None
            e["error"] = e["error"] or f"lost: the attempt wrote no attempt.json (exit {code})"
        else:
            e["label"] = summary.get("label")
        self._line(e, summary)
        if e["label"] in ("PASS", "FAIL"):
            pass
        elif run.termed_at is not None and self.stops >= 2:
            self._retry(e, "stopped")
        else:
            self._retry(e, "INFRA" if e["label"] == "INFRA" else "lost")
        self.record.save()

    def _retry(self, e: dict[str, Any], because: str) -> None:
        """D5: once per slot for INFRA or a lost attempt; always for one stopped by Ctrl-C twice."""
        entries = self.record.entries
        if because != "stopped":
            used = sum(
                1 for x in entries if x["slot"] == e["slot"] and x["because"] in ("INFRA", "lost")
            )
            if used >= RETRIES:
                return
        retry = new_entry(
            max(x["n"] for x in entries) + 1,
            e,
            e,
            e["rep"],
            slot=e["slot"],
            retry_of=e["n"],
            because=because,
        )
        e["retried"] = True
        entries.append(retry)
        if because != "stopped":
            self.say(f"  ↻ retried as #{retry['n']}")

    def _line(self, e: dict[str, Any], summary: dict[str, Any] | None) -> None:
        entries = self.record.entries
        done = sum(1 for x in entries if x["state"] == "done")
        width = len(str(len(entries)))
        took = (summary or {}).get("durationMs")
        secs = f"{took / 1000:.1f} s" if isinstance(took, int) else "-"
        label = e["label"] or "LOST"
        self.say(
            f"[{done:>{width}}/{len(entries)}] {e['task']}  {e['model']}  {label:<5} "
            f"{secs:>8}  {e['stack']}  {e['attemptId']}"
        )


@dataclass(frozen=True)
class _TaskName:
    """Enough of a Task for attempt_id(): its id."""

    id: str


def _console_tail(console: Path) -> str:
    try:
        lines = [
            ln.strip() for ln in console.read_text(encoding="utf-8").splitlines() if ln.strip()
        ]
    except OSError:
        return "no console output"
    lines = [ln for ln in lines if not ln.startswith("$ ")]
    return lines[-1][-300:] if lines else "no console output"


# --- the commands ---------------------------------------------------------------------------------


@dataclass
class Plan:
    tasks: list[PlanTask]
    models: list[PlanModel]
    k: int
    entries: list[dict[str, Any]]
    seed: int = 0


WorldsFor = Callable[[Task, Path], gates.PlanWorlds]


def make_plan(
    task_patterns: list[str],
    model_names: list[str],
    k: int,
    root: Path = ROOT,
    *,
    seed: int = 0,
    worlds_for: WorldsFor = gates.plan_worlds,
) -> Plan:
    if k < 1:
        raise BatchError("-k must be 1 or more")
    try:
        loaded = [load_task(t, root) for t in match_tasks(task_patterns, task_ids(root))]
    except TaskError as err:
        raise BatchError(str(err)) from err
    names: list[str] = []
    for name in (n.strip() for part in model_names for n in part.split(",")):
        if name and name not in names:
            names.append(name)
    if not names:
        raise BatchError("--models: name at least one model")
    try:
        models = [PlanModel(c.name, not c.remote) for c in (choose_model(n) for n in names)]
    except ModelChoiceError as err:
        raise BatchError(str(err)) from err
    # last, so a mistyped model is named before a task's gate is
    tasks, refused = [], []
    for task in loaded:
        try:
            tasks.append(PlanTask.of(task, worlds_for(task, root)))
        except gates.GateError as err:
            refused.append(str(err))
    if refused:
        raise BatchError(
            "a task runs only on the worlds its gate checked:\n  "
            + "\n  ".join(refused)
            + "\nbring them up to date: uv run foundry gate --stale"
        )
    return Plan(tasks, models, k, plan_entries(tasks, models, k, seed), seed)


def describe_plan(plan: Plan, parallel: int, batch_id: str) -> list[str]:
    pairs = len(plan.tasks) * len(plan.models)
    lines = [
        f"batch {batch_id}",
        f"  tasks:     {', '.join(t.id for t in plan.tasks)} ({len(plan.tasks)})",
        "  models:    "
        + ", ".join(
            m.name + (" (local, on this machine, one at a time)" if m.local else "")
            for m in plan.models
        ),
        f"  attempts:  {len(plan.entries)}: each of the {pairs} task × model pairs {plan.k} times",
        f"  worlds:    seed {plan.seed}; usable per task: "
        + ", ".join(
            f"{t.id} {len(t.worlds.usable) if t.worlds else '- (w000)'}" for t in plan.tasks
        ),
        f"  at once:   {parallel}; stacks: "
        + ", ".join(f"{env} ×{n}" for env, n in stack_counts(plan.entries, parallel).items()),
    ]
    if any(not m.local for m in plan.models):
        lines.append(f"  runner:    image {container.image_tag()}, built once if missing")
    return lines


def provenance_warnings(sims: dict[str, Any], harness: dict[str, Any]) -> list[str]:
    warnings = list(harness_warnings(harness))
    if sims.get("dirty"):
        warnings.insert(0, "SIMS has local changes: the code that ran cannot be found in a commit")
    return warnings


def _confirm(ask: Callable[[str], str], question: str) -> bool:
    try:
        return ask(question).strip().lower() in ("y", "yes")
    except EOFError:
        return False


def prepare(
    record: Record, home: Path, say: Callable[[str], None]
) -> dict[str, list[stacks.Stack]]:
    """Stacks for every env with entries left, the runner image once, node once."""
    pending = [e for e in record.entries if e["state"] != "done"]
    if any(e["local"] for e in pending):
        check_node(home)
    if any(not e["local"] for e in pending):
        if record.data.get("image"):
            record.data["image"]["id"] = container.use_image(record.data["image"]["tag"]).id
        else:
            image = container.ensure_image(say=say)
            record.data["image"] = {"tag": image.tag, "id": image.id}
        record.save()
    pools: dict[str, list[stacks.Stack]] = {}
    for env, n in stack_counts(record.entries, int(record.data["parallel"])).items():
        stacks.up(env, n, root=home, say=say)
        pools[env] = [stacks.pool_stack(env, i) for i in range(1, n + 1)]
    return pools


def run(
    task_patterns: list[str],
    model_names: list[str],
    k: int,
    *,
    parallel: int = DEFAULT_PARALLEL,
    timeout: float = DEFAULT_TIMEOUT_S,
    world_seed: int = 0,
    dry_run: bool = False,
    yes: bool = False,
    command_line: str = "",
    home: Path = ROOT,
    say: Callable[[str], None] = lambda line: print(line, flush=True),
    ask: Callable[[str], str] = input,
) -> int:
    """`foundry batch run`: plan, ask, record, prepare, run; the exit code."""
    if parallel < 1:
        raise BatchError("--parallel must be 1 or more")
    plan = make_plan(task_patterns, model_names, k, home, seed=world_seed)
    batch_id = new_batch_id()
    sims = git_pin(home)
    harness = {**git_pin(HARNESS_DIR), "pinned": harness_pin(home)}
    for line in describe_plan(plan, parallel, batch_id):
        say(line)
    for warning in provenance_warnings(sims, harness):
        say(f"  ! {warning}")
    if dry_run:
        return 0
    if not yes and not _confirm(ask, "start? [y/N] "):
        say("not started")
        return NOT_STARTED_EXIT

    record = Record.create(
        home,
        {
            "v": RECORD_VERSION,
            "id": batch_id,
            "command": command_line,
            "createdAt": _now(),
            "endedAt": None,
            "tasks": [
                {
                    "id": t.id,
                    "env": t.env,
                    "hash": t.hash,
                    # the task's worlds.json the worlds were picked from (sha256 of the file)
                    "worlds": t.worlds.hash if t.worlds else None,
                }
                for t in plan.tasks
            ],
            "models": [{"name": m.name, "local": m.local} for m in plan.models],
            "k": plan.k,
            "worldSeed": plan.seed,
            "parallel": parallel,
            "timeoutS": timeout,
            "sims": sims,
            "harness": harness,
            "envs": {env: env_hash(env, home) for env in sorted({t.env for t in plan.tasks})},
            "image": None,
            "stopped": None,
            "resumedAt": [],
            "attempts": plan.entries,
        },
    ).lock()
    say(f"record: {record.path}")
    try:
        return _drive(record, home, say)
    finally:
        record.unlock()


def resume(
    ref: str,
    *,
    yes: bool = False,
    home: Path = ROOT,
    say: Callable[[str], None] = lambda line: print(line, flush=True),
    ask: Callable[[str], str] = input,
) -> int:
    """`foundry batch resume`: what an interrupted batch left, with the image it recorded."""
    record = Record.load(ref, home).lock()
    try:
        say(f"batch {record.id}")
        changed: list[str] = []
        for t in record.data["tasks"]:
            try:
                task = load_task(t["id"], home)
            except TaskError as err:
                raise BatchError(str(err)) from err
            if task.hash != t["hash"]:
                changed.append(f"task {t['id']} changed since the batch started")
            if t.get("worlds"):
                # the entries keep the worlds they were given; say when the gate's view moved
                stale = gates.stale(task, home)
                if stale:
                    changed.append(
                        f"task {t['id']}'s worlds.json is out of date: {'; '.join(stale)}"
                    )
                elif gates.worlds_hash(task) != t["worlds"]:
                    changed.append(f"task {t['id']}'s worlds.json changed since the batch started")
        for env, recorded in record.data["envs"].items():
            if env_hash(env, home) != recorded:
                changed.append(f"envs/{env}/ changed since the batch started (its stacks restart)")
        for line in changed:
            say(f"  ! {line}")
        left = [e for e in record.entries if e["state"] != "done"]
        say(f"  left: {len(left)} of {len(record.entries)} entries")
        if not left:
            say("nothing left to run")
            return 0
        if changed and not yes and not _confirm(ask, "resume anyway? [y/N] "):
            say("not resumed")
            return NOT_STARTED_EXIT
        record.data["resumedAt"].append(_now())
        record.save()
        return _drive(record, home, say)
    finally:
        record.unlock()


def _drive(record: Record, home: Path, say: Callable[[str], None]) -> int:
    try:
        pools = prepare(record, home, say)
    except (stacks.StackError, RunnerError) as err:
        record.data["stopped"] = f"setup broken: {err}"
        record.save()
        say(f"! {err}")
        return NOT_STARTED_EXIT
    except KeyboardInterrupt:
        record.data["stopped"] = "stopped by Ctrl-C before the first attempt"
        record.save()
        say("\n! stopped before the first attempt")
        return STOPPED_EXIT
    scheduler = Scheduler(record, pools, home=home, say=say)
    adopt_left_running(scheduler, say)
    say("")
    code = scheduler.drive()
    end_report(record, home, say)
    return code


def end_report(record: Record, home: Path, say: Callable[[str], None]) -> None:
    """What a batch prints when it ends: the report (src/foundry/report.py), stopped or not."""
    say("")
    built = report.build(record, report.attempts(record, home / RUNS))
    for line in report.render(built).splitlines():
        say(line)


def adopt_left_running(scheduler: Scheduler, say: Callable[[str], None]) -> None:
    """Entries a killed batch left as running: watched while their child still runs, else judged
    by their files at once (the scheduler's first pass)."""
    for e in scheduler.record.entries:
        if e["state"] != "running":
            continue
        if still_ours(e["pid"], e["attemptId"]):
            say(f"  watching #{e['n']} {e['task']} on {e['stack']}, still running from before")
            scheduler.adopt(e, Orphan(e["pid"]))
        else:
            scheduler.adopt(e, Orphan(None))
