"""The `foundry` command.

    uv run foundry run <task> [--model NAME] [--world wNNN] [--timeout S] [--host] [--stack NAME]
    uv run foundry build                                               # the runner image
    uv run foundry show <attempt|latest> [--raw] [--thinking] [--setup]  # read one attempt
    uv run foundry stack up <env> -n N [--recreate] | ls [<env>] | down <env>   # copies of an env
    uv run foundry reset <env> [--world wNNN] [--stack NAME]           # load a world, to look at it
    uv run foundry gate <tasks|patterns> | --stale [--stack NAME]      # check tasks on every world
    uv run foundry batch run --tasks <ids|patterns> --models <names> -k K [--parallel N] ...
    uv run foundry batch resume <batch|latest>                         # many attempts, in parallel
    uv run foundry report <batch|latest> [--json | --list ...]         # pass rates per task × model
    uv run foundry sample <batch|latest> [-n 20] [--seed S]            # attempts to read by hand

`run` starts the runner in a container on the env's agent network (src/foundry/container.py),
building its image first when the code changed; `--host` runs it with node on this machine instead,
as local GGUF models need (Docker on macOS has no GPU). It exits 0 PASS, 2 FAIL, 3 INFRA (our env or
runner failed: not usable as data), 1 when it could not start an attempt at all (an unknown task
or model, the wrong node, no Docker, a stack without the agent network, a stale stack, a missing
image), and 4 when its stack is busy (another run holds it: nothing was touched).

`run` resets the env to a world, w000 by default or `--world w007` (envs/<env>/worlds/<world>.sql).
It uses the env's own stack, or with `--stack todo-s2` one of the copies `stack up` starts
(src/foundry/stacks.py). It holds the stack's lock from its first health check to its label, so a
second run on the same stack is refused, and it removes the runner's container before verify however
the runner ended. SIGTERM is handled like Ctrl-C, so the runner is removed then too.

`reset` loads a world on a stack (the env's own, or `--stack`) and runs nothing, so a person can
look at the world on the env's page. It takes the stack's lock only while it resets: 0 when the world
is loaded, 1 when it could not be (an unknown world, a stale or stopped stack), 4 when a run holds the
stack.

`gate` checks tasks before they are used (src/foundry/gates.py, D16): each task's hand gates on
w000, then its reference and wrong solutions on every world; it writes the task's worlds.json, which
batches need. `--stale` picks the tasks whose worlds.json is missing or out of date. It runs on a free
pooled stack that runs the current code (starting or restarting one if needed), or on `--stack`. It
exits 0 when every worlds.json was written, 2 when a task stopped or was flagged (nothing written, or
written with flags that block it), 3 INFRA, 1 when it could not start, 4 when `--stack` is busy.

`batch` runs tasks × models × K attempts over a pool of stacks, each attempt a `foundry run` child
process, and records them in batches/<batch>/ (src/foundry/batch.py). It names each child's attempt
(`--attempt-id`), gives it the runner image it built once (`--image`) and its place in the batch
(`--batch <batch>:<n>`); those three options are for batches.

`report` and `sample` read a batch's record and its attempts' attempt.json (src/foundry/report.py);
`sample` writes batches/<batch>/review.md and nothing else. Both exit 0, or 1 when the batch cannot
be read (or review.md exists already).

`show` reads one attempt from its event log only (src/foundry/trajectory.py, src/foundry/show.py). It
exits 0 when it printed the attempt and 1 when the attempt cannot be found or its log cannot be read.
"""

from __future__ import annotations

import argparse
import os
import shlex
import shutil
import signal
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from foundry import batch, container, gates, report, show, stacks, trajectory
from foundry.attempt import (
    DEFAULT_TIMEOUT_S,
    HOST,
    Placement,
    RunnerError,
    check_attempt_id,
    check_node,
    check_world,
    run_attempt,
    start_node_runner,
)
from foundry.control import DEFAULT_WORLD, ControlError, EnvDoors
from foundry.models import ModelChoiceError, choose_model
from foundry.task import TaskError, load_task, match_tasks, task_ids


@contextmanager
def _sigterm_as_ctrl_c() -> Iterator[None]:
    """SIGTERM raises KeyboardInterrupt, so a run stopped politely cleans up as on Ctrl-C."""

    def stop(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    before = signal.signal(signal.SIGTERM, stop)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, before)


def _run(args: argparse.Namespace) -> int:
    lock: stacks.StackLock | None = None
    try:
        task = load_task(args.task)
        choice = choose_model(args.model)
        if not (args.host or choice.remote):
            raise RunnerError(
                f"model {choice.name!r} runs locally: local models run on the host, add --host"
            )
        if args.host and args.image:
            raise RunnerError("--image names the runner's container image: not with --host")
        in_batch = batch.parse_ref(args.batch) if args.batch else None
        given_id = check_attempt_id(args.attempt_id, task) if args.attempt_id else None
        world = check_world(args.world, task.env)
        stack = (
            stacks.parse_stack(args.stack, task.env) if args.stack else stacks.own_stack(task.env)
        )
        lock = stacks.StackLock(stack).acquire()
        running_hash = stacks.check_env_code(stack, say=lambda line: print(line, flush=True))
        for name in stacks.remove_leftovers(stack):
            print(f"! removed {name}, left on {stack.name} by an earlier run", flush=True)
        if stack.own:
            doors = EnvDoors.from_env(task.env)
        else:
            doors = EnvDoors.for_stack(task.env, stack.name, stacks.published_ports(stack))
        project = None if stack.own else stack.project
        if args.host:
            check_node()
            place, start = HOST, start_node_runner
        else:
            container.preflight(task.env, project=project)
            image = container.use_image(args.image) if args.image else container.ensure_image()
            place = Placement("container", image.tag, image.id)
            start = container.ContainerRunner(task.env, image.tag, project=project)
    except stacks.StackBusy as err:
        print(f"foundry run: {err}", file=sys.stderr)
        return stacks.BUSY_EXIT
    except (
        TaskError,
        ModelChoiceError,
        ControlError,
        RunnerError,
        stacks.StackError,
        batch.BatchError,
    ) as err:
        if lock is not None:
            lock.release()
        print(f"foundry run: {err}", file=sys.stderr)
        return 1
    on = {"name": stack.name, "own": stack.own, "project": stack.project, "envHash": running_hash}
    try:
        with _sigterm_as_ctrl_c():
            return run_attempt(
                task,
                choice,
                doors,
                start_runner=start,
                place=place,
                timeout=args.timeout,
                stack=on,
                attempt=given_id,
                batch=in_batch,
                world=world,
            ).exit_code
    finally:
        lock.release()


def _stack(args: argparse.Namespace) -> int:
    try:
        if args.action == "up":
            stacks.up(args.env, args.n, recreate=args.recreate)
            return 0
        if args.action == "down":
            return 0 if stacks.down(args.env) else 1
        sys.stdout.write(stacks.render(stacks.describe(args.env)))
        return 0
    except stacks.StackError as err:
        print(f"foundry stack {args.action}: {err}", file=sys.stderr)
        return 1


def _reset(args: argparse.Namespace) -> int:
    lock: stacks.StackLock | None = None
    try:
        world = check_world(args.world, args.env)
        stack = (
            stacks.parse_stack(args.stack, args.env) if args.stack else stacks.own_stack(args.env)
        )
        lock = stacks.StackLock(stack).acquire()
        stacks.check_env_code(stack, say=lambda line: print(line, flush=True))
        ports = _ports_or_none(stack)
        if stack.own:
            doors = EnvDoors.from_env(args.env)
        else:
            doors = EnvDoors.for_stack(args.env, stack.name, ports or {})
        now = datetime.fromisoformat(doors.reset(world)["now"])
    except stacks.StackBusy as err:
        print(f"foundry reset: {err}", file=sys.stderr)
        return stacks.BUSY_EXIT
    except (ControlError, RunnerError, stacks.StackError, ValueError, KeyError) as err:
        print(f"foundry reset: {err}", file=sys.stderr)
        return 1
    finally:
        if lock is not None:
            lock.release()
    page = stacks.page_url(ports) if ports else "-"
    print(f"{stack.name} is at world {world}: {now:%A %Y-%m-%d %H:%M}. Page: {page}")
    return 0


def _ports_or_none(stack: stacks.Stack) -> dict[str, int] | None:
    """The stack's published ports, for its page; None when docker can't say (the reset decides)."""
    try:
        return stacks.published_ports(stack)
    except stacks.StackError:
        return None


def _gate(args: argparse.Namespace) -> int:
    try:
        known = task_ids()
        chosen = match_tasks(args.tasks, known) if args.tasks else known
        if args.stale:
            stale = {t: gates.stale(load_task(t)) for t in chosen}
            chosen = [t for t, reasons in stale.items() if reasons]
            for t in chosen:
                print(f"{t}: {'; '.join(stale[t])}")
            if not chosen:
                print("every worlds.json is fresh: nothing to do")
                return 0
    except TaskError as err:
        print(f"foundry gate: {err}", file=sys.stderr)
        return 1
    try:
        with _sigterm_as_ctrl_c():
            return gates.run_gate(
                chosen, stack_name=args.stack, say=lambda line: print(line, flush=True)
            )
    except KeyboardInterrupt:
        print(
            "foundry gate: stopped; the task being checked has no new worlds.json", file=sys.stderr
        )
        return 130


def _batch(args: argparse.Namespace) -> int:
    try:
        if args.action == "resume":
            return batch.resume(args.batch, yes=args.yes)
        return batch.run(
            args.tasks,
            args.models,
            args.k,
            parallel=args.parallel,
            timeout=args.timeout,
            world_seed=args.world_seed,
            dry_run=args.dry_run,
            yes=args.yes,
            command_line=shlex.join(["foundry", *args.argv]),
        )
    except batch.BatchError as err:
        print(f"foundry batch {args.action}: {err}", file=sys.stderr)
        return 1


def _build(_args: argparse.Namespace) -> int:
    return container.build_command()


def _use_color(choice: str) -> bool:
    return choice == "always" or (
        choice == "auto" and sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    )


def _write(text: str) -> None:
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except BrokenPipeError:
        # a pager or `head` closed the pipe early: not an error
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115


def _show(args: argparse.Namespace) -> int:
    try:
        traj = trajectory.load(args.attempt)
    except trajectory.ShowError as err:
        print(f"foundry show: {err}", file=sys.stderr)
        return 1
    color = _use_color(args.color)
    _write(show.render(traj, raw=args.raw, thinking=args.thinking, setup=args.setup, color=color))
    return 0


def _report(args: argparse.Namespace) -> int:
    if not args.list and (args.label or args.task or args.model):
        print("foundry report: --label, --task and --model go with --list", file=sys.stderr)
        return 1
    try:
        record, done = report.load(args.batch)
    except report.ReportError as err:
        print(f"foundry report: {err}", file=sys.stderr)
        return 1
    color = _use_color(args.color)
    if args.list:
        chosen = report.select(done, label=args.label, task=args.task, model=args.model)
        _write(report.render_list(chosen, color=color))
    elif args.json:
        _write(report.report_json(report.build(record, done)))
    else:
        width = shutil.get_terminal_size((100, 24)).columns
        _write(report.render(report.build(record, done), color=color, width=width))
    return 0


def _sample(args: argparse.Namespace) -> int:
    try:
        path, sample = report.write_sample(
            args.batch, args.n, fail=args.fail, seed=args.seed, force=args.force
        )
    except report.ReportError as err:
        print(f"foundry sample: {err}", file=sys.stderr)
        return 1
    labels = [a.label for a in sample.picks]
    print(
        f"{len(labels)} attempts ({labels.count('PASS')} PASS, {labels.count('FAIL')} FAIL), "
        f"seed {sample.seed}: {path}"
    )
    for note in sample.notes:
        print(f"! {note}")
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
        description=(
            "Run one attempt. Exit code: 0 PASS, 2 FAIL, 3 INFRA, 1 not started, 4 stack busy."
        ),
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
    run.add_argument(
        "--stack",
        metavar="NAME",
        help="run on this copy of the env, for example todo-s2 (default: the env's own stack)",
    )
    run.add_argument(
        "--world",
        default=DEFAULT_WORLD,
        metavar="NAME",
        help=f"reset the env to this world, envs/<env>/worlds/NAME.sql (default {DEFAULT_WORLD})",
    )
    # for batches (src/foundry/batch.py), which start each attempt as a child `foundry run`
    run.add_argument(
        "--batch", metavar="BATCH:N", help="for batches: this attempt is entry N of that batch"
    )
    run.add_argument("--attempt-id", metavar="ID", help="for batches: the attempt's id, given")
    run.add_argument(
        "--image",
        metavar="TAG",
        help="for batches: use this runner image, which must exist; never build one",
    )
    run.set_defaults(handler=_run)

    stack = commands.add_parser(
        "stack",
        help="start, list or remove copies of an env (stacks), for runs side by side",
        description=(
            "Stacks are copies of an env, each its own Compose project with its own database and "
            "ports, for one attempt at a time. The env's own stack is never touched here."
        ),
    )
    actions = stack.add_subparsers(dest="action", required=True, metavar="<action>")
    up = actions.add_parser(
        "up",
        help="start <env>-s1 … <env>-sN on the env code on disk",
        description="Start stacks <env>-s1 … <env>-sN; running ones on the current env code are kept.",
    )
    up.add_argument("env", help="the env, for example todo")
    up.add_argument("-n", type=int, required=True, help="how many stacks")
    up.add_argument(
        "--recreate", action="store_true", help="remove and start every one fresh, current or not"
    )
    up.set_defaults(handler=_stack)
    ls = actions.add_parser("ls", help="list stacks: state, env code, busy or free, page and ports")
    ls.add_argument("env", nargs="?", help="only this env's stacks (default: every env's)")
    ls.set_defaults(handler=_stack)
    down = actions.add_parser(
        "down", help="remove the env's stacks and their volumes (not the env's own stack)"
    )
    down.add_argument("env", help="the env, for example todo")
    down.set_defaults(handler=_stack)

    reset = commands.add_parser(
        "reset",
        help="load a world on a stack, to look at it on the page; runs nothing",
        description=(
            "Reset a stack to a world and run nothing. Exit code: 0 loaded, 1 not loaded, "
            "4 stack busy."
        ),
    )
    reset.add_argument("env", help="the env, for example todo")
    reset.add_argument(
        "--world",
        default=DEFAULT_WORLD,
        metavar="NAME",
        help=f"the world, envs/<env>/worlds/NAME.sql (default {DEFAULT_WORLD})",
    )
    reset.add_argument(
        "--stack",
        metavar="NAME",
        help="this copy of the env, for example todo-s2 (default: the env's own stack)",
    )
    reset.set_defaults(handler=_reset)

    gate = commands.add_parser(
        "gate",
        help="check tasks on every world (hand gates, reference and wrong solutions); writes worlds.json",
        description=(
            "Check each task before use (D16): its hand gates on w000, then on every world the "
            "untouched world must FAIL and the reference PASS; wrong solutions label each world's "
            "traps. Writes tasks/<env>/<id>/worlds.json. Exit code: 0 written, 2 stopped or flagged, "
            "3 INFRA, 1 not started, 4 stack busy."
        ),
    )
    gate.add_argument(
        "tasks", nargs="*", metavar="TASK", help="task ids or patterns, quoted: todo/001 'todo/*'"
    )
    gate.add_argument(
        "--stale",
        action="store_true",
        help="only the tasks whose worlds.json is missing or out of date (all tasks if none named)",
    )
    gate.add_argument(
        "--stack",
        metavar="NAME",
        help="run on this copy of the env, for example todo-s2 (default: a free one, started if needed)",
    )
    gate.set_defaults(handler=_gate)

    batches = commands.add_parser(
        "batch",
        help="run tasks × models × K attempts over copies of their envs, in parallel",
        description=(
            "A batch runs every (task, model) pair K times, rep by rep, at most --parallel attempts "
            "at once over stacks it starts, each attempt a `foundry run`; it is recorded in "
            "batches/<batch>/. Ctrl-C once: no new attempts; twice: stop the running ones. "
            "Exit code: 0 every attempt done, 1 not started or the setup broke, 130 stopped."
        ),
    )
    batch_actions = batches.add_subparsers(dest="action", required=True, metavar="<action>")
    batch_run = batch_actions.add_parser(
        "run",
        help="plan a batch, show it, and run it",
        description="Plan a batch, show it and ask, then run it.",
    )
    batch_run.add_argument(
        "--tasks",
        nargs="+",
        required=True,
        metavar="TASK",
        help="task ids or patterns, quoted: todo/001 'todo/*' 'todo/00[1-5]'",
    )
    batch_run.add_argument(
        "--models",
        nargs="+",
        required=True,
        metavar="NAME",
        help="entries of config/runner.json, separated by commas: glm-5.3,glm-5.3-flash",
    )
    batch_run.add_argument(
        "-k", type=int, required=True, help="how many attempts at each task × model pair"
    )
    batch_run.add_argument(
        "--parallel",
        type=int,
        default=batch.DEFAULT_PARALLEL,
        metavar="N",
        help=f"attempts at once, over every env (default {batch.DEFAULT_PARALLEL})",
    )
    batch_run.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_S,
        metavar="S",
        help=f"each attempt's time limit in seconds (default {DEFAULT_TIMEOUT_S:.0f})",
    )
    batch_run.add_argument(
        "--world-seed",
        type=int,
        default=0,
        metavar="N",
        help="picks each task's world per rep from its worlds.json; the same seed, the same worlds "
        "(default 0)",
    )
    batch_run.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    batch_run.add_argument("--yes", action="store_true", help="start without asking")
    batch_run.set_defaults(handler=_batch)
    batch_resume = batch_actions.add_parser(
        "resume",
        help="run what an interrupted batch left",
        description="Run the entries a stopped or killed batch left, with the image it recorded.",
    )
    batch_resume.add_argument("batch", help="a batch id under batches/, or 'latest'")
    batch_resume.add_argument(
        "--yes", action="store_true", help="resume without asking when tasks or envs changed"
    )
    batch_resume.set_defaults(handler=_batch)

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

    reporter = commands.add_parser(
        "report",
        help="pass rates per task × model of a batch, or its attempts with --list",
        description=(
            "Pass rates per task × model, from batches/<batch>/batch.json and the attempt.json of "
            "each attempt it names. The rate is PASS out of PASS + FAIL; INFRA (and lost) attempts "
            "never count in it. Under each row, the verifier's FAIL reasons and the INFRA reasons, "
            "with counts. A task edited during the batch gets one row per version."
        ),
    )
    reporter.add_argument("batch", help="a batch id under batches/, or 'latest'")
    shown = reporter.add_mutually_exclusive_group()
    shown.add_argument("--json", action="store_true", help="the report as JSON")
    shown.add_argument(
        "--list", action="store_true", help="list the attempts instead, to open with foundry show"
    )
    reporter.add_argument(
        "--label",
        type=str.upper,
        choices=batch.LABELS,
        help="with --list: only attempts with this label (INFRA includes lost ones)",
    )
    reporter.add_argument("--task", help="with --list: only tasks matching this, e.g. 'todo/*'")
    reporter.add_argument("--model", help="with --list: only this model")
    reporter.add_argument(
        "--color",
        choices=("auto", "always", "never"),
        default="auto",
        help="auto: colour in a terminal unless NO_COLOR is set (default)",
    )
    reporter.set_defaults(handler=_report)

    sampler = commands.add_parser(
        "sample",
        help="pick attempts of a batch to read by hand, into batches/<batch>/review.md",
        description=(
            "Pick attempts for hand review: FAILs up to --fail, every task at least once, the rest "
            "PASSes, spread over tasks and models; never INFRA. The same seed picks the same "
            "attempts. Writes batches/<batch>/review.md, and never over one that exists."
        ),
    )
    sampler.add_argument("batch", help="a batch id under batches/, or 'latest'")
    sampler.add_argument(
        "-n", type=int, default=report.DEFAULT_SAMPLE, help="how many attempts (default 20)"
    )
    sampler.add_argument(
        "--fail", type=int, metavar="N", help="how many of them FAIL (default 30 %% of n)"
    )
    sampler.add_argument("--seed", type=int, help="the random seed (default: a new one, printed)")
    sampler.add_argument(
        "--force", action="store_true", help="write review.md even if one exists (it is replaced)"
    )
    sampler.set_defaults(handler=_sample)

    return parser


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "gate" and not args.tasks and not args.stale:
        parser.error("gate: name the tasks, or give --stale")
    args.argv = argv
    return args.handler(args)
