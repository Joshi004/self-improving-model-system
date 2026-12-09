"""The `foundry` command.

    uv run foundry run <task>         # one attempt at a task (sub-phase 2.2)
    uv run foundry show <attempt>     # read one attempt in the terminal (sub-phase 2.7)

Both commands are placeholders until their sub-phase builds them.
"""

from __future__ import annotations

import argparse
import sys


def _not_built(sub_phase: str):
    def handler(args: argparse.Namespace) -> int:
        print(f"foundry {args.command}: not built yet (sub-phase {sub_phase})", file=sys.stderr)
        return 1

    return handler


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

    run = commands.add_parser("run", help="run one attempt at a task")
    run.add_argument("task", help="task id, for example todo/001")
    run.set_defaults(handler=_not_built("2.2"))

    show = commands.add_parser("show", help="read one attempt in the terminal")
    show.add_argument("attempt", help="attempt id, or 'latest'")
    show.set_defaults(handler=_not_built("2.7"))

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)
