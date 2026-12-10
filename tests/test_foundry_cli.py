"""The `foundry` command's shape: it parses, and its commands exist."""

from __future__ import annotations

import pytest

from foundry.cli import main
from foundry.task import ROOT


def test_help_lists_the_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0
    out = capsys.readouterr().out
    assert "run" in out and "show" in out


def test_show_prints_a_recorded_attempt(capsys: pytest.CaptureFixture[str]) -> None:
    fixture = ROOT / "tests" / "fixtures" / "events" / "todo-001-glm-5.3-flash"
    assert main(["show", str(fixture), "--color", "never"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Attempt 2026-12-09T11-59-29Z_todo-001_b989e5")
    assert "\x1b[" not in out


def test_show_refuses_an_unknown_attempt(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["show", "no-such-attempt"]) == 1
    assert "no attempt 'no-such-attempt'" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["run", "todo/999"], "tasks/todo/999/task.yaml: not found"),
        (["run", "todo/001", "--model", "nope"], "unknown model 'nope'"),
        (["run", "todo/001", "--world", "w1"], "a world is named w and three digits"),
        (["run", "todo/001", "--world", "../w000"], "a world is named w and three digits"),
        (["run", "todo/001", "--world", "w999"], "envs/todo/worlds/w999.sql does not exist"),
    ],
)
def test_run_refuses_an_unknown_task_model_or_world(
    argv: list[str], says: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # exit 1: no attempt was started, nothing was touched
    assert main(argv) == 1
    assert says in capsys.readouterr().err


def test_a_command_is_required() -> None:
    with pytest.raises(SystemExit) as exit_:
        main([])
    assert exit_.value.code != 0
