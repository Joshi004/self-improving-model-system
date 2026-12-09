"""An attempt's log as a trajectory (src/foundry/trajectory.py): every line claimed once, model lines
grouped by position, tool lines by callId. Checked on three recorded attempts: a PASS on
glm-5.3-flash, a local Qwen FAIL, and a runner stopped by its timeout (INFRA)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from dotenv import dotenv_values

from foundry.events import EVENTS_FILE, EventLog
from foundry.task import ROOT
from foundry.trajectory import (
    SECTIONS,
    ModelTurn,
    Note,
    ShowError,
    ToolStep,
    Trajectory,
    load,
    resolve,
)

FIXTURES = ROOT / "tests" / "fixtures" / "events"
PASS = FIXTURES / "todo-001-glm-5.3-flash"
LOCAL_FAIL = FIXTURES / "todo-001-local-qwen-fail"
TIMEOUT = FIXTURES / "todo-001-timeout-infra"
ALL = [PASS, LOCAL_FAIL, TIMEOUT]


def turns(traj: Trajectory) -> list[ModelTurn]:
    return [s for s in traj.steps if isinstance(s, ModelTurn)]


def tools(traj: Trajectory) -> list[ToolStep]:
    return [s for s in traj.steps if isinstance(s, ToolStep)]


@pytest.mark.parametrize("fixture", ALL, ids=lambda p: p.name)
def test_every_line_is_claimed_exactly_once(fixture: Path) -> None:
    traj = load(str(fixture))
    claimed = [seq for name in SECTIONS for seq in traj.sections[name]]
    claimed += [seq for step in traj.steps for seq in step.seqs]
    assert sorted(claimed) == [e["seq"] for e in traj.events]
    assert not [s for s in traj.steps if isinstance(s, Note) and s.kind == "other"]


@pytest.mark.parametrize("fixture", ALL, ids=lambda p: p.name)
def test_raw_keeps_each_line_as_it_is_in_the_file(fixture: Path) -> None:
    traj = load(str(fixture))
    assert list(traj.raw.values()) == (fixture / EVENTS_FILE).read_text().splitlines()
    assert traj.problems == []


@pytest.mark.parametrize("fixture", [LOCAL_FAIL, TIMEOUT], ids=lambda p: p.name)
def test_the_new_fixtures_hold_no_secret(fixture: Path) -> None:
    for name in (EVENTS_FILE, "attempt.json"):
        text = (fixture / name).read_text()
        for marker in ("SIMS_CONTROL_TOKEN", "BITDEER_API_KEY", "Bearer "):
            assert marker not in text, marker
        for env_file, key in (
            (ROOT / ".env", "BITDEER_API_KEY"),
            (ROOT / "envs/todo/.env", "SIMS_CONTROL_TOKEN"),
        ):
            value = dotenv_values(env_file).get(key) if env_file.is_file() else None
            if value:
                assert value not in text, f"{key}'s value is in {fixture.name}/{name}"


def test_a_pass_reads_as_four_turns_and_four_tool_calls() -> None:
    traj = load(str(PASS))
    assert [t.calls for t in turns(traj)] == [
        ["tool_search"],
        ["todo__list_tasks"],
        ["todo__complete_task", "todo__complete_task"],
        [],
    ]
    steps = tools(traj)
    assert [s.name for s in steps] == [
        "tool_search",
        "todo__list_tasks",
        "todo__complete_task",
        "todo__complete_task",
    ]
    # tool_search is the harness's own read: no approval asked
    assert steps[0].approval is None and steps[0].decision == "auto"
    assert all(s.approval and s.approval["decision"] is True for s in steps[1:])
    assert all(s.has_result for s in steps)
    # the list call went through a session retry: 400, initialize, initialized, then 200
    assert [x["response"]["status"] for x in steps[1].exchanges] == [400, 200, 202, 200]
    assert [s.args for s in steps[2:]] == [{"task_id": 5}, {"task_id": 6}]
    # each remote turn carries its model request
    assert all(len(t.tries) == 1 for t in turns(traj))


def test_a_pass_has_the_prompt_as_sent_and_a_final_answer() -> None:
    traj = load(str(PASS))
    assert traj.prompt_seen is not None
    assert traj.prompt_seen.startswith("[Current local time: Thursday 2026-12-03")
    assert traj.prompt_seen.endswith("Mark every overdue task in my Home list as done.")
    assert traj.system_prompt and traj.system_prompt.startswith("You are a helpful AI assistant")
    assert traj.final_answer and traj.final_answer.startswith("Done!")
    assert traj.no_answer is None
    assert traj.summary["label"] == "PASS"


def test_a_local_run_groups_by_position_not_by_round() -> None:
    traj = load(str(LOCAL_FAIL))
    found = turns(traj)
    assert len(found) == 6
    # the last turn's text says round 4 after the inference-call of round 5: it stays in round 5
    last = found[-1]
    assert last.round == 5
    rounds = [traj.line(seq)["data"].get("round") for seq in last.seqs]
    assert 4 in rounds
    assert last.text.strip().startswith("Based on the Home list")
    # local turns report tokens through inference-sent, not model requests
    assert all(t.sent and not t.tries for t in found)
    # the whitespace-only text of the other turns is not an answer
    assert all(not t.text.strip() for t in found[:-1])
    assert traj.final_answer and traj.final_answer.startswith("Based on the Home list")
    assert traj.summary["label"] == "FAIL"


def test_a_tool_result_keeps_what_the_harness_added_for_the_model() -> None:
    traj = load(str(LOCAL_FAIL))
    repeats = [s for s in tools(traj) if isinstance(s.result, dict) and "hookContext" in s.result]
    assert len(repeats) == 3


def test_a_timed_out_runner_has_no_final_answer_and_says_why() -> None:
    traj = load(str(TIMEOUT))
    found = turns(traj)
    assert len(found) == 3
    # the last turn was cut short: its request went out and nothing came back
    assert not (found[-1].text or found[-1].tries or found[-1].calls)
    assert traj.final_answer is None
    assert traj.no_answer == "runner timed out after 3 s and was stopped"
    assert traj.summary["label"] == "INFRA"
    assert traj.sections["end"] and not traj.first("runner", "report")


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


def test_a_stopped_stack_reads_as_three_lines(tmp_path: Path) -> None:
    log = EventLog(tmp_path / EVENTS_FILE)
    log.append("control", "attempt-start", header())
    log.append("control", "health", {"when": "before", "ok": False, "services": None})
    log.append("control", "label", {"label": "INFRA", "reasons": ["env unhealthy"]})
    traj = load(str(tmp_path))
    assert traj.steps == []
    assert traj.sections["header"] == [0] and traj.sections["setup"] == [1]
    assert traj.prompt_seen is None
    assert traj.no_answer == "the runner was not started"


def test_unknown_lines_and_folds_get_their_own_steps(tmp_path: Path) -> None:
    log = EventLog(tmp_path / EVENTS_FILE)
    log.append("control", "attempt-start", header())
    log.append("harness", "inference-call", {"call": {"round": 0, "messages": []}})
    log.append("harness", "fold", {"phase": "done", "summary": "earlier: listed", "foldedTurns": 3})
    log.append("harness", "error", {"message": "engine crashed", "name": "EngineError"})
    log.append("harness", "something-new", {"x": 1})
    log.append("control", "label", {"label": "INFRA", "reasons": []})
    traj = load(str(tmp_path))
    notes = [s for s in traj.steps if isinstance(s, Note)]
    assert [(n.kind, n.title) for n in notes] == [
        ("summary", "older turns folded into a summary (3 turns)"),
        ("error", "harness error: EngineError"),
        ("other", "harness/something-new"),
    ]
    assert notes[0].body == "earlier: listed" and notes[1].body == "engine crashed"
    assert json.loads(notes[2].body) == {"x": 1}


def test_latest_is_the_newest_attempt_with_a_log(tmp_path: Path) -> None:
    for name in ("2026-12-09T10-00-00Z_todo-001_aaaaaa", "2026-12-09T11-00-00Z_todo-001_bbbbbb"):
        (tmp_path / name).mkdir()
        shutil.copy(PASS / EVENTS_FILE, tmp_path / name / EVENTS_FILE)
    # newer, but from before the event log
    (tmp_path / "2026-12-09T12-00-00-000Z_todo-001").mkdir()
    assert resolve("latest", tmp_path).parent.name == "2026-12-09T11-00-00Z_todo-001_bbbbbb"
    assert resolve("2026-12-09T10-00-00Z_todo-001_aaaaaa", tmp_path).parent.name.endswith("aaaaaa")


@pytest.mark.parametrize(
    ("attempt", "says"),
    [
        ("nope", "no attempt 'nope'"),
        ("2026-12-09T12-00-00-000Z_todo-001", "has no events.jsonl"),
        ("latest", "no attempt with an events.jsonl"),
    ],
)
def test_an_attempt_that_cannot_be_read_is_refused(tmp_path: Path, attempt: str, says: str) -> None:
    (tmp_path / "2026-12-09T12-00-00-000Z_todo-001").mkdir()
    with pytest.raises(ShowError, match=says):
        resolve(attempt, tmp_path)


def test_a_broken_line_is_refused(tmp_path: Path) -> None:
    (tmp_path / EVENTS_FILE).write_text('{"v":1,"seq":0}\nnot json\n')
    with pytest.raises(ShowError, match="line 2 is not a log line"):
        load(str(tmp_path))
