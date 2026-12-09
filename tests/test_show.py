"""The terminal reader's text (src/foundry/show.py), on the recorded attempts."""

from __future__ import annotations

from pathlib import Path

import pytest

from foundry.events import EVENTS_FILE
from foundry.show import render
from foundry.task import ROOT
from foundry.trajectory import load

FIXTURES = ROOT / "tests" / "fixtures" / "events"
PASS = FIXTURES / "todo-001-glm-5.3-flash"
LOCAL_FAIL = FIXTURES / "todo-001-local-qwen-fail"
TIMEOUT = FIXTURES / "todo-001-timeout-infra"


def text(fixture: Path, **options: bool) -> str:
    return render(load(str(fixture)), **options)


def test_the_parts_come_in_order() -> None:
    out = text(PASS)
    parts = ["Attempt ", "\nSetup\n", "\nPrompt (as the model saw it)\n", "\nSteps\n", "\nEnd\n"]
    parts += ["\nFinal answer\n", "\nVerdict\n"]
    places = [out.index(part) for part in parts]
    assert places == sorted(places)
    assert out.splitlines()[0].endswith("PASS")


def test_a_pass_shows_each_step() -> None:
    out = text(PASS)
    assert "[1] " in out and "[8] " in out and "[9] " not in out
    assert 'tool todo__complete_task {"task_id": 5}' in out
    assert "tools/call 400 · initialize 200 · notifications/initialized 202 · tools/call 200" in out
    assert "approval  none asked (auto, effect read)" in out
    assert "776 in, 76 out (53 reasoning), 0 cached" in out
    assert "tasks 5 changed: done false → true" in out
    # a JSON body is shown pretty-printed, not as an escaped string
    assert '"title": "Pay electricity bill"' in out


def test_no_colour_means_no_escape_codes() -> None:
    assert "\x1b[" not in text(PASS, color=False)
    assert "\x1b[" in text(PASS, color=True)


def test_thinking_is_folded_unless_asked() -> None:
    thought = "I need to find overdue tasks in the Home list."
    assert thought not in text(PASS)
    assert "--thinking to show" in text(PASS)
    assert thought in text(PASS, thinking=True)


def test_setup_folds_the_system_prompt_and_tool_definitions_unless_asked() -> None:
    line = "Request one action at a time"
    assert line not in text(PASS)
    full = text(PASS, setup=True)
    assert line in full and "Tool definitions" in full and '"parameters"' in full


@pytest.mark.parametrize("fixture", [PASS, LOCAL_FAIL, TIMEOUT], ids=lambda p: p.name)
def test_raw_prints_every_line_as_recorded(fixture: Path) -> None:
    out = text(fixture, raw=True)
    for line in (fixture / EVENTS_FILE).read_text().splitlines():
        assert line in out
    assert "raw {" not in text(fixture)


def test_a_repeated_result_shows_what_the_harness_told_the_model() -> None:
    assert "hookContext: This call returned the same result the last 2 times" in text(LOCAL_FAIL)


def test_a_timeout_says_why_there_is_no_answer() -> None:
    out = text(TIMEOUT)
    assert "none: runner timed out after 3 s and was stopped" in out
    assert "none recorded (the run stopped during this turn)" in out
    assert "report    none written" in out
    assert "- runner wrote no report (exit code None)" in out
    assert out.splitlines()[0].endswith("INFRA")
