"""The `foundry` command's shape: it parses, and its commands exist."""

from __future__ import annotations

import pytest

from foundry.cli import main


def test_help_lists_the_commands(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_:
        main(["--help"])
    assert exit_.value.code == 0
    out = capsys.readouterr().out
    assert "run" in out and "show" in out


def test_show_is_not_built_yet(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["show", "latest"]) != 0
    assert "not built yet" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["run", "todo/999"], "tasks/todo/999/task.yaml: not found"),
        (["run", "todo/001", "--model", "nope"], "unknown model 'nope'"),
    ],
)
def test_run_refuses_an_unknown_task_or_model(
    argv: list[str], says: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # exit 1: no attempt was started, nothing was touched
    assert main(argv) == 1
    assert says in capsys.readouterr().err


def test_a_command_is_required() -> None:
    with pytest.raises(SystemExit) as exit_:
        main([])
    assert exit_.value.code != 0
