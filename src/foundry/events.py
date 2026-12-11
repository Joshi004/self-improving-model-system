"""The attempt's event log, as Foundry control writes and reads it: runs/<attempt>/events.jsonl.

One JSON object per line, in the order things happened, each `{v, seq, t, source, kind, data}`. It is
the single raw record of an attempt: attempt.json, the reader (2.7) and training data are built from
it. The runner's half is written by foundry/runner/events.ts; the line format is
foundry/schema/events.v1.schema.json.

Two writers, never at once, one counter:
    1. control writes the opening lines (attempt-start, health, reset, today, runner-start) and puts
       the next seq into spec.json;
    2. the runner appends from there, its report last;
    3. after the runner has exited, control resumes after the last whole line and writes the closing
       lines (runner-exit, health, verify, label).
A log is never rewritten. A runner killed mid-line leaves a cut-off last line: control then adds only a
newline and says so in runner-exit (`cutOff`), and that one line is the only one a reader may skip.

    uv run python -m foundry.events runs/<attempt>      # check one log against the schema
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from foundry.task import ROOT

EVENTS_VERSION = 1
EVENTS_FILE = "events.jsonl"
SCHEMA_FILE = ROOT / "foundry" / "schema" / "events.v1.schema.json"
SUMMARY_VERSION = 1

Event = dict[str, Any]


class LogError(ValueError):
    """The log cannot be read as a log: a line that is not JSON and is not a reported cut-off."""


def now_iso() -> str:
    """UTC with milliseconds and a Z, as the runner's `new Date().toISOString()` writes it."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True)
class Tail:
    # the seq of the last whole line; None for an empty log
    last_seq: int | None
    # the last line had no newline: a writer stopped mid-line
    cut_off: bool


class EventLog:
    """Control's writer. One line per append, flushed at once."""

    def __init__(self, path: Path, next_seq: int = 0, clock: Callable[[], str] = now_iso) -> None:
        self.path = path
        self._next = next_seq
        self._clock = clock

    @property
    def next_seq(self) -> int:
        return self._next

    def append(self, source: str, kind: str, data: dict[str, Any]) -> Event:
        line = {
            "v": EVENTS_VERSION,
            "seq": self._next,
            "t": self._clock(),
            "source": source,
            "kind": kind,
            "data": data,
        }
        text = json.dumps(line, ensure_ascii=False, separators=(",", ":")) + "\n"
        with self.path.open("a", encoding="utf-8") as out:
            out.write(text)
        self._next += 1
        return line

    def resume(self) -> Tail:
        """After the runner: continue after the last whole line, closing a cut-off one."""
        raw = self.path.read_bytes() if self.path.exists() else b""
        lines = raw.decode("utf-8", errors="replace").splitlines()
        no_newline = bool(raw) and not raw.endswith(b"\n")
        if no_newline:
            with self.path.open("ab") as out:
                out.write(b"\n")
        # a last line that still parses was whole, only its newline missing
        cut_off = no_newline and _parse(lines[-1]) is None
        last = next((line["seq"] for line in map(_parse, reversed(lines)) if line), None)
        if last is not None:
            self._next = last + 1
        return Tail(last, cut_off)


def _parse(text: str) -> Event | None:
    try:
        line = json.loads(text)
    except ValueError:
        return None
    if not isinstance(line, dict) or not isinstance(line.get("seq"), int):
        return None
    return line


def read_events(path: Path) -> list[Event]:
    """Every line, in order. A line that does not parse is skipped only when the line after it is
    control's runner-exit saying the runner's last line was cut off; any other one is an error."""
    texts = path.read_text(encoding="utf-8").splitlines()
    parsed = [_parse(text) for text in texts]
    events: list[Event] = []
    for number, line in enumerate(parsed, start=1):
        if line is not None:
            events.append(line)
            continue
        after = parsed[number] if number < len(parsed) else None
        reported = (
            after is not None
            and (after.get("source"), after.get("kind")) == ("control", "runner-exit")
            and (after.get("data") or {}).get("cutOff") is True
        )
        if not reported:
            raise LogError(f"{path}: line {number} is not a log line")
    return events


def validate(path: Path) -> list[str]:
    """Everything wrong with one log; an empty list means it is a whole, valid version-1 log."""
    from jsonschema import Draft202012Validator

    try:
        events = read_events(path)
    except (OSError, LogError) as err:
        return [str(err)]
    validator = Draft202012Validator(json.loads(SCHEMA_FILE.read_text(encoding="utf-8")))
    problems: list[str] = []
    for index, event in enumerate(events):
        where = f"line seq {event.get('seq')} ({event.get('source')}/{event.get('kind')})"
        for error in validator.iter_errors(event):
            at = "/".join(str(part) for part in error.absolute_path) or "line"
            problems.append(f"{where}: {at}: {error.message}")
        if event.get("seq") != index:
            problems.append(f"{where}: expected seq {index}")
    if not events:
        return ["the log is empty"]
    if line_key(events[0]) != ("control", "attempt-start"):
        problems.append("the first line is not control/attempt-start")
    labels = [e for e in events if line_key(e) == ("control", "label")]
    if len(labels) != 1 or line_key(events[-1]) != ("control", "label"):
        problems.append("the log does not end with exactly one control/label line")
    return problems


def line_key(event: Event) -> tuple[Any, Any]:
    return event.get("source"), event.get("kind")


def first_line(events: list[Event], source: str, kind: str) -> Event | None:
    return next((e for e in events if line_key(e) == (source, kind)), None)


def line_data(event: Event | None) -> dict[str, Any]:
    data = event.get("data") if event else None
    return data if isinstance(data, dict) else {}


def runner_report(events: list[Event]) -> dict[str, Any] | None:
    """The runner's report (its last `runner/report` line), or None when it wrote none we can use."""
    reports = [e for e in events if line_key(e) == ("runner", "report")]
    report = line_data(reports[-1]) if reports else None
    if not report or not isinstance(report.get("infraReasons"), list):
        return None
    return report


def summary(events: list[Event]) -> dict[str, Any]:
    """attempt.json: a short summary of the attempt, built from its log and nothing else."""
    start_line = first_line(events, "control", "attempt-start")
    start = line_data(start_line)
    task = start.get("task") or {}
    env = start.get("env") or {}
    model = start.get("model") or {}
    entry = model.get("entry") or {}
    remote = entry.get("type") == "remote"
    run = start.get("run") or {}
    read = line_data(first_line(events, "control", "today"))
    today = read.get("today")
    health = {
        line_data(e).get("when"): {k: v for k, v in line_data(e).items() if k != "when"}
        for e in events
        if line_key(e) == ("control", "health")
    }
    runner_start = first_line(events, "control", "runner-start")
    runner_exit = first_line(events, "control", "runner-exit")
    label_line = first_line(events, "control", "label")
    report = runner_report(events) or {}
    clock = report.get("clock") if isinstance(report.get("clock"), dict) else {}
    calls = (report.get("bridge") or {}).get("calls") or []
    outcomes = Counter(call.get("outcome") for call in calls)
    model_report = report.get("modelReport")
    exit_data = line_data(runner_exit)

    return {
        "v": SUMMARY_VERSION,
        "attemptId": start.get("attemptId"),
        "task": task.get("id"),
        # sha256 over task.yaml and verifier.py (src/foundry/task.py)
        "taskHash": task.get("hash"),
        "env": env.get("name"),
        "envHash": env.get("hash"),
        # the harness catalogue model the run was shaped for
        "model": entry.get("student") if remote else entry.get("id"),
        # which entry of config/runner.json ran, and whether --model chose it
        "modelChoice": {
            "name": model.get("name"),
            "type": entry.get("type"),
            "source": model.get("source"),
        },
        # the remote model that answered, at the window it simulated; null when it ran locally
        "remote": (
            {
                "name": model.get("name"),
                "remoteId": entry.get("id"),
                "ctxSize": entry.get("ctxSize"),
            }
            if remote
            else None
        ),
        "prompt": start.get("prompt"),
        # the prompt as the model read it, its date slots filled from the world's today (since 3.4e;
        # absent in older logs, whose prompts had no slots)
        "filledPrompt": read.get("prompt"),
        # the date the user turn was stamped with: the env's today, never the machine's clock;
        # since 3.4b also the world's local date and time it was stamped at (`now`)
        "clock": (
            {"today": today}
            | ({"now": read["now"]} if "now" in read else {})
            | {"stampedAt": clock.get("stampedAt"), "source": "GET /meta/today"}
            if today
            else None
        ),
        "defer": run.get("defer"),
        "maxToolRounds": run.get("maxToolRounds"),
        # which tool definitions the model saw; the definitions are in the log's runner/tools line
        "toolsHash": report.get("toolsHash"),
        "sims": start.get("sims"),
        "harness": start.get("harness"),
        "image": start.get("image"),
        "imageId": start.get("imageId"),
        # which stack the attempt ran on (since 3.1; absent in older logs): {name, own, project, envHash}
        "stack": start.get("stack"),
        # the batch the attempt was run in (since 3.2; absent in older logs): {id, n}
        "batch": start.get("batch"),
        # the world the env was reset to (since 3.4b; absent in older logs, which ran on the seed)
        "world": start.get("world"),
        "startedAt": start_line.get("t") if start_line else None,
        "durationMs": _ms_between(start_line, label_line),
        "label": line_data(label_line).get("label"),
        "reasons": line_data(label_line).get("reasons", []),
        "verdict": line_data(first_line(events, "control", "verify")).get("verdict"),
        "health": {"before": health.get("before"), "after": health.get("after")},
        "toolCalls": report.get("toolCalls", 0),
        "toolOutcomes": {k: outcomes.get(k, 0) for k in ("ok", "tool_error", "infra")},
        "modelUsage": (
            {
                "requests": model_report.get("requests"),
                "usage": model_report.get("usage"),
                "budgetHit": model_report.get("budgetHit"),
            }
            if isinstance(model_report, dict)
            else None
        ),
        "runner": (
            {
                # host or container
                "how": line_data(runner_start).get("how"),
                "exitCode": exit_data.get("exitCode"),
                "durationMs": exit_data.get("durationMs"),
                "cutOff": exit_data.get("cutOff"),
            }
            if runner_exit
            else None
        ),
        "spec": line_data(runner_start).get("spec") if runner_start else None,
        "log": EVENTS_FILE,
        "lines": len(events),
    }


def _ms_between(first: Event | None, last: Event | None) -> int | None:
    try:
        a = datetime.fromisoformat(str(first["t"]))  # type: ignore[index]
        b = datetime.fromisoformat(str(last["t"]))  # type: ignore[index]
    except (TypeError, KeyError, ValueError):
        return None
    return int((b - a).total_seconds() * 1000)


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m foundry.events runs/<attempt>[/events.jsonl]", file=sys.stderr)
        return 1
    path = Path(args[0])
    if path.is_dir():
        path = path / EVENTS_FILE
    problems = validate(path)
    if problems:
        print(f"{path}: {len(problems)} problem(s)")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    events = read_events(path)
    sources = Counter(str(e["source"]) for e in events)
    print(
        f"{path}: valid, {len(events)} lines ({', '.join(f'{s} {n}' for s, n in sources.items())})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
