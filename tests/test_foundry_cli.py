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


@pytest.mark.parametrize("argv", [["run", "todo/001"], ["show", "latest"]])
def test_unbuilt_commands_fail_clearly(argv: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert main(argv) != 0
    assert "not built yet" in capsys.readouterr().err


def test_a_command_is_required() -> None:
    with pytest.raises(SystemExit) as exit_:
        main([])
    assert exit_.value.code != 0
