"""The `foundry` command.

    uv run foundry run <task> [--model NAME] [--timeout S]   # one attempt at a task
    uv run foundry show <attempt>                             # read one attempt (sub-phase 2.7)

`run` exits 0 PASS, 2 FAIL, 3 INFRA (our env or runner failed: not usable as data), and 1 when it
could not start an attempt at all (an unknown task or model, the wrong node). `show` is a
placeholder until 2.7.
"""

from __future__ import annotations

import argparse
import sys

from foundry.attempt import DEFAULT_TIMEOUT_S, RunnerError, check_node, run_attempt
from foundry.control import ControlError, EnvDoors
from foundry.models import ModelChoiceError, choose_model
from foundry.task import TaskError, load_task


def _not_built(sub_phase: str):
    def handler(args: argparse.Namespace) -> int:
        print(f"foundry {args.command}: not built yet (sub-phase {sub_phase})", file=sys.stderr)
        return 1

    return handler


def _run(args: argparse.Namespace) -> int:
    try:
        task = load_task(args.task)
        choice = choose_model(args.model)
        doors = EnvDoors.from_env(task.env)
        check_node()
    except (TaskError, ModelChoiceError, ControlError, RunnerError) as err:
        print(f"foundry run: {err}", file=sys.stderr)
        return 1
    return run_attempt(task, choice, doors, timeout=args.timeout).exit_code


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="foundry",
        description=(
            "Foundry runs agent attempts on SIMS tasks and records them. "
            "Control (this command) resets and verifies the app; the runner "
            "(foundry/runner/) runs the qvac-harness loop."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="<command>")

    run = commands.add_parser(
        "run",
        help="run one attempt at a task",
        description="Run one attempt. Exit code: 0 PASS, 2 FAIL, 3 INFRA, 1 not started.",
    )
    run.add_argument("task", help="task id, for example todo/001")
    run.add_argument(
        "--model", help='an entry of config/runner.json, for this run only (default: its "model")'
    )
    run.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        metavar="S",
        help=f"stop the runner after this many seconds (default {DEFAULT_TIMEOUT_S:.0f})",
    )
    run.set_defaults(handler=_run)

    show = commands.add_parser("show", help="read one attempt in the terminal")
    show.add_argument("attempt", help="attempt id, or 'latest'")
    show.set_defaults(handler=_not_built("2.7"))

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)
