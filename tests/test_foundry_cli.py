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


def test_gate_needs_tasks_or_stale(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["gate"])
    assert exit_.value.code == 2
    assert "name the tasks, or give --stale" in capsys.readouterr().err


def test_gate_refuses_a_pattern_that_matches_no_task(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["gate", "mail/*"]) == 1
    assert "'mail/*': matches no task" in capsys.readouterr().err


def test_gate_stale_has_nothing_to_do_when_every_worlds_json_is_fresh(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The shipped tasks' worlds.json are committed fresh (tests/test_task_gates.py checks it)."""
    assert main(["gate", "--stale", "todo/*"]) == 0
    assert capsys.readouterr().out == "every worlds.json is fresh: nothing to do\n"


def test_gate_refuses_tasks_of_two_envs_on_one_stack(monkeypatch: pytest.MonkeyPatch) -> None:
    import dataclasses

    from foundry import gates

    said: list[str] = []
    load = gates.load_task

    def two_envs(task_id: str, root: object = ROOT) -> object:
        task = load("todo/001", root)
        if task_id == "todo/001":
            return task
        return dataclasses.replace(task, id="calendar/001", env="calendar")

    monkeypatch.setattr(gates, "load_task", two_envs)
    code = gates.run_gate(["todo/001", "calendar/001"], stack_name="todo-s1", say=said.append)
    assert code == 1
    assert said == ["foundry gate: --stack names one stack; these tasks are in calendar, todo"]
