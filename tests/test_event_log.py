"""The event log as control writes and reads it (src/foundry/events.py), and its schema
(foundry/schema/events.v1.schema.json). One real log, recorded on glm-5.3-flash, is checked whole."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from dotenv import dotenv_values

from foundry.events import (
    EVENTS_FILE,
    EventLog,
    LogError,
    read_events,
    runner_report,
    summary,
    validate,
)
from foundry.task import ROOT

FIXTURE = ROOT / "tests" / "fixtures" / "events" / "todo-001-glm-5.3-flash"
CLOCK = "2026-12-09T10:00:00.000Z"


def lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def a_log(tmp_path: Path) -> EventLog:
    return EventLog(tmp_path / EVENTS_FILE, clock=lambda: CLOCK)


def header() -> dict[str, Any]:
    pin = {"commit": "abc", "dirty": False}
    return {
        "attemptId": "a1",
        "task": {"id": "todo/001", "env": "todo", "hash": "sha256:t"},
        "env": {"name": "todo", "hash": "sha256:e"},
        "sims": pin,
        "harness": pin,
        "image": None,
        "model": {"name": "m", "source": "config", "entry": {"type": "local", "id": "Qwen"}},
        "prompt": "Do it.",
        "doors": ["mcp"],
        "tools": ["todo__list_tasks"],
        "run": {"defer": True, "maxToolRounds": 10},
    }


def whole_log(tmp_path: Path) -> EventLog:
    """The smallest log that is whole: header, health, label."""
    log = a_log(tmp_path)
    log.append("control", "attempt-start", header())
    log.append("control", "health", {"when": "before", "ok": False, "services": None})
    log.append("control", "label", {"label": "INFRA", "reasons": ["env unhealthy"]})
    return log


def test_a_line_is_the_envelope_and_seq_counts_up(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "reset", {"ok": True})
    log.append("control", "today", {"today": "2026-12-03", "source": "GET /meta/today"})
    assert lines(log.path) == [
        {"v": 1, "seq": 0, "t": CLOCK, "source": "control", "kind": "reset", "data": {"ok": True}},
        {
            "v": 1,
            "seq": 1,
            "t": CLOCK,
            "source": "control",
            "kind": "today",
            "data": {"today": "2026-12-03", "source": "GET /meta/today"},
        },
    ]
    assert log.next_seq == 2


def test_resume_continues_after_the_runners_last_line(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "runner-start", {})
    runner = EventLog(log.path, next_seq=1)
    runner.append("runner", "start", {})
    runner.append("runner", "report", {})
    tail = log.resume()
    assert (tail.last_seq, tail.cut_off, log.next_seq) == (2, False, 3)


def test_resume_closes_a_cut_off_line_without_changing_it(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "runner-start", {})
    with log.path.open("a") as out:
        out.write('{"v":1,"seq":1,"t":"20')
    before = log.path.read_text()
    tail = log.resume()
    assert (tail.last_seq, tail.cut_off, log.next_seq) == (0, True, 1)
    assert log.path.read_text() == before + "\n"


def test_a_whole_line_missing_only_its_newline_is_not_cut_off(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "runner-start", {})
    with log.path.open("a") as out:
        out.write(
            json.dumps(
                {"v": 1, "seq": 1, "t": CLOCK, "source": "runner", "kind": "report", "data": {}}
            )
        )
    tail = log.resume()
    assert (tail.last_seq, tail.cut_off, log.next_seq) == (1, False, 2)


def test_resume_on_a_log_the_runner_never_touched(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "runner-start", {})
    assert log.resume().last_seq == 0 and log.next_seq == 1


def test_a_broken_line_is_an_error_unless_runner_exit_reported_it(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "runner-start", {})
    with log.path.open("a") as out:
        out.write("not json\n")
    log.append("control", "runner-exit", {"cutOff": False})
    with pytest.raises(LogError, match="line 2 is not a log line"):
        read_events(log.path)

    other = EventLog(tmp_path / "other.jsonl")
    other.append("control", "runner-start", {})
    with other.path.open("a") as out:
        out.write('{"cut\n')
    other.append("control", "runner-exit", {"cutOff": True})
    assert [e["kind"] for e in read_events(other.path)] == ["runner-start", "runner-exit"]


def test_a_whole_log_validates(tmp_path: Path) -> None:
    assert validate(whole_log(tmp_path).path) == []


def test_a_header_with_the_harness_pin_validates(tmp_path: Path) -> None:
    """2.4 adds `harness.pinned`; logs written before it (the fixture) stay valid without it."""
    log = a_log(tmp_path)
    log.append(
        "control",
        "attempt-start",
        header() | {"harness": {"commit": "abc", "dirty": False, "pinned": "abc"}},
    )
    log.append("control", "label", {"label": "INFRA", "reasons": ["x"]})
    assert validate(log.path) == []


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (lambda e: e.update(v=2), "v: 1 was expected"),
        (lambda e: e.update(extra=1), "Additional properties are not allowed"),
        (lambda e: e.update(t="yesterday"), "t: 'yesterday' does not match"),
        (lambda e: e.update(source="human"), "source: 'human' is not one of"),
        (lambda e: e.update(kind="attempt-begin"), "kind: 'attempt-begin' is not one of"),
        (lambda e: e["data"].pop("env"), "'env' is a required property"),
        (lambda e: e["data"]["sims"].update(commit=5), "sims/commit: 5 is not of type"),
        (lambda e: e["data"]["harness"].update(pinned=5), "harness/pinned: 5 is not of type"),
        (lambda e: e.update(seq=3), "expected seq 0"),
    ],
)
def test_the_schema_refuses_a_bad_line(tmp_path: Path, change: Any, problem: str) -> None:
    path = whole_log(tmp_path).path
    events = lines(path)
    change(events[0])
    path.write_text("".join(json.dumps(e) + "\n" for e in events))
    assert any(problem in p for p in validate(path)), validate(path)


def test_a_log_must_start_with_the_header_and_end_with_one_label(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "health", {"when": "before", "ok": True, "services": {}})
    problems = validate(log.path)
    assert "the first line is not control/attempt-start" in problems
    assert "the log does not end with exactly one control/label line" in problems


def test_harness_lines_may_carry_any_event_the_harness_adds(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    log.append("control", "attempt-start", header())
    log.append("harness", "some-future-event", {"anything": [1, 2]})
    log.append("harness", "content", {"text": "hi"})
    log.append("control", "label", {"label": "FAIL", "reasons": []})
    # a joined text line must say how it was joined; any other kind is only checked as an object
    assert validate(log.path) == [
        f"line seq 2 (harness/content): data: '{field}' is a required property"
        for field in ("pieces", "tStart", "tEnd")
    ]


def test_runner_report_is_the_last_usable_report_line(tmp_path: Path) -> None:
    log = a_log(tmp_path)
    assert runner_report(read_events(whole_log(tmp_path).path)) is None
    log.append("runner", "report", {"infraReasons": "not a list"})
    assert runner_report(read_events(log.path)) is None
    log.append("runner", "report", {"infraReasons": ["x"]})
    assert runner_report(read_events(log.path)) == {"infraReasons": ["x"]}


def test_the_summary_of_an_attempt_that_never_started(tmp_path: Path) -> None:
    out = summary(read_events(whole_log(tmp_path).path))
    assert out["label"] == "INFRA" and out["reasons"] == ["env unhealthy"]
    assert out["health"] == {"before": {"ok": False, "services": None}, "after": None}
    assert out["runner"] is None and out["spec"] is None and out["clock"] is None
    assert out["model"] == "Qwen" and out["remote"] is None
    assert out["durationMs"] == 0 and out["lines"] == 3


# --- one real attempt, recorded on glm-5.3-flash ----------------------------------------------


def test_the_recorded_log_validates() -> None:
    assert validate(FIXTURE / EVENTS_FILE) == []


def test_the_recorded_attempt_json_is_rebuilt_from_its_log() -> None:
    written = json.loads((FIXTURE / "attempt.json").read_text())
    rebuilt = summary(read_events(FIXTURE / EVENTS_FILE))
    # the summary only gains fields (imageId and runner.how since 2.5): what was written then is
    # rebuilt the same now
    assert {k: v for k, v in rebuilt.items() if k in written} | {
        "runner": {k: v for k, v in rebuilt["runner"].items() if k in written["runner"]}
    } == written
    assert rebuilt["imageId"] is None and rebuilt["runner"]["how"] == "host"


def test_the_recorded_log_holds_every_part_of_the_attempt() -> None:
    events = read_events(FIXTURE / EVENTS_FILE)
    kinds = {(e["source"], e["kind"]) for e in events}
    for kind in [
        ("control", "attempt-start"),
        ("control", "verify"),
        ("control", "label"),
        ("runner", "tools"),
        ("runner", "approval"),
        ("runner", "report"),
        ("harness", "inference-call"),
        ("harness", "tool-call"),
        ("harness", "tool-result"),
        ("model", "request"),
        ("mcp", "exchange"),
    ]:
        assert kind in kinds, kind
    calls = [e for e in events if (e["source"], e["kind"]) == ("harness", "tool-call")]
    approvals = [e for e in events if (e["source"], e["kind"]) == ("runner", "approval")]
    assert len(approvals) == len([c for c in calls if c["data"]["name"] != "tool_search"])
    # every model request the runner counted is in the log
    report = runner_report(events)
    assert report is not None
    first_sends = [e for e in events if e["source"] == "model" and e["data"]["try"] == 0]
    assert report["modelReport"]["requests"] == len(first_sends)


def test_the_recorded_log_holds_no_secret() -> None:
    text = (FIXTURE / EVENTS_FILE).read_text()
    for name in ("SIMS_CONTROL_TOKEN", "BITDEER_API_KEY", "Bearer "):
        assert name not in text, name
    # and not the values on this machine, when it has them
    for env_file, key in (
        (ROOT / ".env", "BITDEER_API_KEY"),
        (ROOT / "envs/todo/.env", "SIMS_CONTROL_TOKEN"),
    ):
        value = dotenv_values(env_file).get(key) if env_file.is_file() else None
        if value:
            assert value not in text, f"{key}'s value is in the log"
