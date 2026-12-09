"""The `foundry` command.

    uv run foundry run <task> [--model NAME] [--timeout S] [--host]   # one attempt at a task
    uv run foundry build                                               # the runner image
    uv run foundry show <attempt|latest> [--raw] [--thinking] [--setup]  # read one attempt

`run` starts the runner in a container on the env's agent network (src/foundry/container.py),
building its image first when the code changed; `--host` runs it with node on this machine instead,
as local GGUF models need (Docker on macOS has no GPU). It exits 0 PASS, 2 FAIL, 3 INFRA (our env or
runner failed: not usable as data), and 1 when it could not start an attempt at all (an unknown task
or model, the wrong node, no Docker, a stack without the agent network).

`show` reads one attempt from its event log only (src/foundry/trajectory.py, src/foundry/show.py). It
exits 0 when it printed the attempt and 1 when the attempt cannot be found or its log cannot be read.
"""

from __future__ import annotations

import argparse
import os
import sys

from foundry import container, show, trajectory
from foundry.attempt import (
    DEFAULT_TIMEOUT_S,
    HOST,
    Placement,
    RunnerError,
    check_node,
    run_attempt,
    start_node_runner,
)
from foundry.control import ControlError, EnvDoors
from foundry.models import ModelChoiceError, choose_model
from foundry.task import TaskError, load_task


def _run(args: argparse.Namespace) -> int:
    try:
        task = load_task(args.task)
        choice = choose_model(args.model)
        if not (args.host or choice.remote):
            raise RunnerError(
                f"model {choice.name!r} runs locally: local models run on the host, add --host"
            )
        doors = EnvDoors.from_env(task.env)
        if args.host:
            check_node()
            place, start = HOST, start_node_runner
        else:
            container.preflight(task.env)
            image = container.ensure_image()
            place = Placement("container", image.tag, image.id)
            start = container.ContainerRunner(task.env, image.tag)
    except (TaskError, ModelChoiceError, ControlError, RunnerError) as err:
        print(f"foundry run: {err}", file=sys.stderr)
        return 1
    return run_attempt(
        task, choice, doors, start_runner=start, place=place, timeout=args.timeout
    ).exit_code


def _build(_args: argparse.Namespace) -> int:
    return container.build_command()


def _show(args: argparse.Namespace) -> int:
    try:
        traj = trajectory.load(args.attempt)
    except trajectory.ShowError as err:
        print(f"foundry show: {err}", file=sys.stderr)
        return 1
    color = args.color == "always" or (
        args.color == "auto" and sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    )
    text = show.render(traj, raw=args.raw, thinking=args.thinking, setup=args.setup, color=color)
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except BrokenPipeError:
        # a pager or `head` closed the pipe early: not an error
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115
    return 0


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
    run.add_argument(
        "--host",
        action="store_true",
        help="run the runner with node on this machine, not in a container (local models need it)",
    )
    run.set_defaults(handler=_run)

    build = commands.add_parser(
        "build",
        help="build the runner image for the code on disk and print its tag",
        description="Build the runner's image (foundry/runner/Dockerfile) unless it exists already.",
    )
    build.set_defaults(handler=_build)

    reader = commands.add_parser(
        "show",
        help="read one attempt in the terminal",
        description=(
            "Print one attempt from its event log: header, setup, the prompt as the model saw it, "
            "numbered steps, the end of the run, the final answer and the verdict."
        ),
    )
    reader.add_argument(
        "attempt", help="an attempt id under runs/, 'latest', or a path to a folder or log"
    )
    reader.add_argument(
        "--raw", action="store_true", help="print each part's log lines, as recorded, under it"
    )
    reader.add_argument("--thinking", action="store_true", help="show the model's thinking")
    reader.add_argument(
        "--setup",
        action="store_true",
        help="show the full system prompt and tool definitions",
    )
    reader.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="auto: colour in a terminal unless NO_COLOR is set (default)",
    )
    reader.set_defaults(handler=_show)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)
