"""The gate: the checks a task passes before it is used (docs/implementation/phase-3.md, 3.4d; D16).

    rule 1  the hand gates (tasks/<env>/<id>/gates.json) pass on w000; an untouched w000 that PASSes
            is a warning (the task is already done there), not a problem
    rule 2  on every world the task uses, the reference solution PASSes; a world is left out quietly
            only when every reason the reference FAILs is a `setup error` (the world lacks what the task
            needs); any other reason stops the gate for the owner. A world whose untouched state
            already PASSes is used, marked already done, with a warning (owner, 2026-12-11: tasks whose
            answer is "nothing to do" are allowed, D8)
    rule 3  wrong solutions label the traps each world has; one that PASSes on every usable world is
            flagged, and a flag blocks the task until it is resolved (owner, 2026-12-11)
    rule 4  at least MIN_USABLE usable worlds

A task's solutions are in its `solution.py`: `solve(tools)`, the reference, and `wrong_<trap>(tools)`,
plausible misreadings of the prompt. They act through the task's own MCP tools (src/foundry/toolbox.py).

On each world (`gate_world`), one run per solution: reset, read the world's clock, run, verify. The
reference's run also verifies the untouched world first (verify only reads, so they share one reset).
How a world is classed, in this order:
  - INFRA: the env failed (a door, a tool answer marked sims/infra, a clock that isn't the world's).
    The run is retried once; if it fails again and the env is unhealthy, the task stops as INFRA.
  - error: a solution raised, called a tool outside the task's, or got an error answer. Never a trap.
  - stop:  the setup errors differ before and after the reference (a verifier must decide them from
           the start state); or the reference FAILs with any reason that isn't a setup error; or a
           wrong solution FAILs with a setup error.
  - left out: the reference FAILs with setup errors only. The wrong solutions don't run.
  - used:  the reference PASSes. Each wrong solution that FAILs marks its trap on the world. If the
           untouched world PASSed too, the world is marked already done and the gate warns (a
           verifier that passes everything is still caught by rule 3 and the hand gates' near misses).
Every world is checked before the task is decided, so a stop shows every world it happens on.

The outcome (`GateResult.outcome`): `stopped` (a hand gate, an error, a stop, or rule 4), else `infra`,
else `flagged` (rule 3), else `written`. `worlds.json` is written for `written` and `flagged` only, and
only if the task's inputs didn't change while the gate ran.

`worlds.json` records what it was computed from (`inputs`): the task (task.yaml, verifier.py), gates.json,
solution.py, src/sims/verify and the env's verdict parts (src/foundry/provenance.py's verdict_hash).
`stale()` says what changed since; `plan_worlds()` gives a batch the usable worlds, or refuses.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import time
import traceback
from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foundry import stacks
from foundry.control import (
    DEFAULT_WORLD,
    ControlError,
    EnvDoors,
    WorldClock,
    describe_health,
    world_names,
)
from foundry.label import clock_mismatch
from foundry.provenance import files_hash, verdict_hash
from foundry.task import ROOT, Task, TaskError, load_task, task_hash
from foundry.toolbox import ToolboxError, ToolboxInfra, open_toolbox

Say = Callable[[str], None]

# Bump when this file's or the toolbox's rules change: every worlds.json becomes stale.
GATE_VERSION = 2
MIN_USABLE = 10
SETUP = "setup error"
WORLDS_FILE = "worlds.json"
SOLUTION_FILE = "solution.py"
ABOUT = (
    "Written by `uv run foundry gate <task>` (src/foundry/gates.py, docs/implementation/phase-3.md "
    "3.4d); don't edit it by hand. A batch runs the task only on the worlds marked use, and refuses this "
    "file once `from` no longer matches the files, or while it has flags."
)
# what each input of `from` covers, for stale()'s reasons
INPUTS = {
    "task": "task.yaml or verifier.py",
    "gates": "gates.json",
    "solution": SOLUTION_FILE,
    "verify": "src/sims/verify",
    "env": "the env (db, worlds, backend, mcp, control or verify.toml)",
}


class GateError(RuntimeError):
    """A task the gate cannot check as it stands (a missing or malformed file)."""


# (task, the world's clock) -> a toolbox for one solution run: src/foundry/toolbox.py's, or a fake in
# tests. What the gate reads from it after the run: `infra` and `refused`.
OpenToolbox = Callable[[Task, WorldClock], AbstractContextManager[Any]]


# --- rule 1: the hand gates --------------------------------------------------------------------


@dataclass(frozen=True)
class HandCase:
    kind: str  # "start", "correct" or "near_miss"
    name: str
    case: dict[str, Any]

    @property
    def id(self) -> str:
        """As pytest names it: `start`, `correct:<name>`, `miss:<name>`."""
        if self.kind == "start":
            return "start"
        return f"{'miss' if self.kind == 'near_miss' else self.kind}:{self.name}"


def hand_cases(task_dir: Path) -> list[HandCase]:
    """The untouched start state, then gates.json's correct cases and near misses."""
    file = task_dir / "gates.json"
    if not file.is_file():
        raise GateError(f"{_where(task_dir)}/gates.json: not found")
    try:
        gates = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as err:
        raise GateError(f"{_where(task_dir)}/gates.json: not JSON: {err}") from err
    out = [HandCase("start", "start", {"steps": []})]
    for kind, key in (("correct", "correct"), ("near_miss", "near_misses")):
        for case in gates.get(key, []):
            out.append(HandCase(kind, case["name"], case))
    return out


@dataclass(frozen=True)
class CaseResult:
    """One hand gate's outcome: a problem breaks rule 1; a warning is only said."""

    problem: str | None = None
    warning: str | None = None


ALREADY_DONE_W000 = (
    f"the untouched start state PASSes on {DEFAULT_WORLD}: the task is already done there"
)


def run_case(doors: EnvDoors, task_id: str, case: HandCase) -> CaseResult:
    """One hand gate on w000: a problem when its verdict isn't what gates.json says."""
    doors.reset(DEFAULT_WORLD)
    for method, path, *body in case.case["steps"]:
        answer = doors.backend(method, path, body[0] if body else None)
        if not answer.is_success:
            return CaseResult(
                f"step {method} {path} failed: HTTP {answer.status_code} {answer.text[:200]}"
            )
    verdict = doors.verify(task_id)
    reasons, warnings = verdict.get("reasons") or [], verdict.get("warnings") or []
    if case.kind == "correct":
        if not verdict["passed"]:
            return CaseResult(f"should PASS, FAILed: {reasons}")
        want = case.case.get("expect_warning")
        if want and not any(want in w for w in warnings):
            return CaseResult(f"PASSed without the warning {want!r}: {warnings}")
        return CaseResult()
    if verdict["passed"]:
        if case.kind == "start":
            # owner, 2026-12-11: a task may be already done (D8); said, not refused
            return CaseResult(warning=ALREADY_DONE_W000)
        return CaseResult(f"a near miss PASSed: {case.case.get('why', case.case['steps'])}")
    if not reasons:
        return CaseResult("FAILed without a reason")
    want = case.case.get("expect_reason")
    if want and not any(want in r for r in reasons):
        return CaseResult(f"FAILed without the reason {want!r}: {reasons}")
    return CaseResult()


def run_hand_gates(doors: EnvDoors, task_id: str, task_dir: Path) -> tuple[list[str], list[str]]:
    """Every hand gate of the task: its problems and its warnings, each starting with the case's id.
    No problem: rule 1 holds."""
    problems, warnings = [], []
    for case in hand_cases(task_dir):
        found = run_case(doors, task_id, case)
        if found.problem:
            problems.append(f"{case.id}: {found.problem}")
        if found.warning:
            warnings.append(f"{case.id}: {found.warning}")
    return problems, warnings


# --- the solutions -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Solution:
    solve: Callable[[Any], Any]
    # trap name (the function's name without `wrong_`) -> the wrong solution, sorted by name
    wrongs: Mapping[str, Callable[[Any], Any]]


def load_solution(task: Task) -> Solution:
    """Imports the task's solution.py (on the host: it only calls tools, never reads the database)."""
    file = task.dir / SOLUTION_FILE
    where = f"{_where(task.dir)}/{SOLUTION_FILE}"
    if not file.is_file():
        raise GateError(f"{where}: not found")
    spec = importlib.util.spec_from_file_location(f"solution_{task.env}_{task.dir.name}", file)
    if spec is None or spec.loader is None:
        raise GateError(f"{where}: cannot be imported")
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as err:
        raise GateError(f"{where}: does not import: {type(err).__name__}: {err}") from err
    solve = getattr(module, "solve", None)
    if not callable(solve):
        raise GateError(f"{where}: has no solve(tools)")
    wrongs = {
        name.removeprefix("wrong_"): fn
        for name, fn in sorted(vars(module).items())
        if name.startswith("wrong_") and callable(fn)
    }
    if "" in wrongs:
        raise GateError(f"{where}: `wrong_` needs the trap's name after it")
    return Solution(solve=solve, wrongs=wrongs)


# --- rule 2 and 3: one world ---------------------------------------------------------------------


@dataclass
class Run:
    """One solution run on one world."""

    verdict: dict[str, Any] | None = None
    untouched: dict[str, Any] | None = None
    infra: str | None = None
    error: str | None = None


class StackDown(RuntimeError):
    """The env is unhealthy after a run failed twice: the task stops as INFRA."""


def run_solution(
    doors: EnvDoors,
    task: Task,
    world: str,
    name: str,
    fn: Callable[[Any], Any],
    open_toolbox: OpenToolbox,
    *,
    untouched: bool = False,
) -> Run:
    """Reset to `world`, (verify the untouched world,) run the solution, verify. Never raises for the
    env or the solution: both end up in the Run."""
    try:
        doors.reset(world)
        clock = doors.world_clock()
        if clock.world != world:
            return Run(infra=f"the app reports world {clock.world}, reset to {world}")
        before = doors.verify(task.id) if untouched else None
        mismatch = clock_mismatch(before, now=clock.now)
        if mismatch:
            return Run(infra=mismatch)
        tools: Any = None
        try:
            with open_toolbox(task, clock) as tools:
                fn(tools)
        except ToolboxInfra as err:
            return Run(infra=f"{name}: {err}")
        except ToolboxError as err:
            if tools is not None and tools.infra is not None:
                return Run(infra=f"{name}: {tools.infra}")
            return Run(error=f"{name}: {err}")
        except Exception as err:  # noqa: BLE001  # a solution's own error, whatever it is
            if tools is not None and tools.infra is not None:
                return Run(infra=f"{name}: {tools.infra}")
            return Run(error=f"{name} raised {_raised(err)}")
        if tools.infra is not None:
            return Run(infra=f"{name}: {tools.infra}")
        if tools.refused:
            return Run(error=f"{name} called tools outside the task's: {', '.join(tools.refused)}")
        verdict = doors.verify(task.id)
        mismatch = clock_mismatch(verdict, now=clock.now)
        if mismatch:
            return Run(infra=mismatch)
    except ControlError as err:
        return Run(infra=str(err))
    return Run(verdict=verdict, untouched=before)


@dataclass
class WorldResult:
    world: str
    use: bool = False
    traps: list[str] = field(default_factory=list)
    already_done: bool = False  # used, and the untouched world PASSed too: the gate warns
    why: list[str] = field(default_factory=list)  # left out: the reference's setup errors
    stops: list[str] = field(default_factory=list)  # rule 2: for the owner
    errors: list[str] = field(default_factory=list)  # a solution that didn't run as written
    infra: list[str] = field(default_factory=list)

    def describe(self) -> str:
        if self.infra:
            return f"INFRA: {'; '.join(self.infra)}"
        if self.errors:
            return f"ERROR: {'; '.join(self.errors)}"
        if self.stops:
            return f"STOP: {'; '.join(self.stops)}"
        if self.use:
            done = "already done, " if self.already_done else ""
            return f"used, {done}traps: {', '.join(self.traps) or 'none'}"
        return f"left out: {'; '.join(self.why)}"


def gate_world(
    doors: EnvDoors,
    task: Task,
    world: str,
    solution: Solution,
    open_toolbox: OpenToolbox,
    say: Say = lambda _line: None,
) -> WorldResult:
    out = WorldResult(world)

    def run(name: str, fn: Callable[[Any], Any], *, untouched: bool = False) -> Run | None:
        """The run, retried once for INFRA; None (recorded in `out`) if it isn't a verdict."""
        result = run_solution(doors, task, world, name, fn, open_toolbox, untouched=untouched)
        if result.infra:
            say(f"  {world}: INFRA, retrying once: {result.infra}")
            result = run_solution(doors, task, world, name, fn, open_toolbox, untouched=untouched)
            if result.infra:
                health = doors.health()
                if not health.ok:
                    raise StackDown(
                        f"{result.infra}; the env is unhealthy: {describe_health(health)}"
                    )
        if result.infra:
            out.infra.append(result.infra)
            return None
        if result.error:
            out.errors.append(result.error)
            return None
        return result

    ref = run("solve", solution.solve, untouched=True)
    if ref is None:
        return out
    before, after = ref.untouched or {}, ref.verdict or {}
    setup_before, setup_after = _setup(before), _setup(after)
    if setup_before != setup_after:
        out.stops.append(
            "the setup errors differ before and after the reference (a verifier decides them from the "
            f"start state): before {setup_before}, after {setup_after}"
        )
    elif not after.get("passed"):
        others = [r for r in after.get("reasons") or [] if not r.startswith(SETUP)]
        if others:
            out.stops.append(f"the reference FAILs: {others}")
        else:
            out.why = list(after.get("reasons") or [])
    if out.stops or out.why:
        return out

    out.use = True
    # nothing to do here: used, and said (owner, 2026-12-11; D8)
    out.already_done = bool(before.get("passed"))
    for trap, fn in solution.wrongs.items():
        wrong = run(f"wrong_{trap}", fn)
        if wrong is None or wrong.verdict is None:
            continue
        if wrong.verdict["passed"]:
            continue
        setup = _setup(wrong.verdict)
        if setup:
            out.stops.append(f"wrong_{trap} FAILs with a setup error: {setup}")
        else:
            out.traps.append(trap)
    if out.stops or out.errors or out.infra:
        out.use = False
        out.traps = []
        out.already_done = False
    return out


# --- the task --------------------------------------------------------------------------------------


@dataclass
class GateResult:
    task: str
    hand_cases: int = 0
    hand: list[str] = field(default_factory=list)  # rule 1's problems
    hand_warnings: list[str] = field(default_factory=list)  # said, not problems
    hand_infra: str | None = None
    worlds: list[WorldResult] = field(default_factory=list)
    wrongs: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)  # rule 3
    rule4: str | None = None
    aborted: str | None = None  # the env went down: the task stopped as INFRA
    inputs: dict[str, str] = field(default_factory=dict)
    changed: bool = False  # the inputs changed while the gate ran

    @property
    def usable(self) -> list[WorldResult]:
        return [w for w in self.worlds if w.use]

    @property
    def outcome(self) -> str:
        if self.hand or self.rule4 or any(w.stops or w.errors for w in self.worlds):
            return "stopped"
        if self.hand_infra or self.aborted or any(w.infra for w in self.worlds):
            return "infra"
        if self.changed:
            return "changed"
        return "flagged" if self.flags else "written"


def check_task(
    task: Task,
    doors: EnvDoors,
    open_toolbox: OpenToolbox,
    *,
    worlds: Sequence[str],
    solution: Solution,
    inputs_now: Callable[[], dict[str, str]],
    say: Say = lambda _line: None,
) -> GateResult:
    """Rules 1 to 4 on one task; writes nothing (write_worlds does)."""
    result = GateResult(task=task.id, wrongs=list(solution.wrongs), inputs=inputs_now())
    result.hand_cases = len(hand_cases(task.dir))
    say(f"{task.id}: rule 1, {result.hand_cases} hand gates on {DEFAULT_WORLD}")
    try:
        result.hand, result.hand_warnings = run_hand_gates(doors, task.id, task.dir)
    except ControlError as err:
        result.hand_infra = str(err)
    for line in result.hand:
        say(f"  {line}")
    for line in result.hand_warnings:
        say(f"  ! {line}")

    say(f"{task.id}: rule 2, {len(worlds)} worlds")
    for world in worlds:
        try:
            checked = gate_world(doors, task, world, solution, open_toolbox, say)
        except StackDown as err:
            result.aborted = f"{world}: {err}"
            say(f"  {world}: the env is down, stopping: {err}")
            break
        result.worlds.append(checked)
        say(f"  {world}: {checked.describe()}")

    usable = result.usable
    if not result.aborted:
        for trap in result.wrongs:
            if usable and not any(trap in w.traps for w in usable):
                result.flags.append(
                    f"wrong_{trap} PASSes on every usable world: either it isn't really wrong, or "
                    "the verifier is too loose"
                )
        if len(usable) < MIN_USABLE:
            result.rule4 = f"{len(usable)} usable worlds; a task needs at least {MIN_USABLE}"
    result.changed = inputs_now() != result.inputs
    return result


def summary(result: GateResult, worlds_path: str) -> list[str]:
    """What `foundry gate` prints once a task is done."""
    outcome = result.outcome
    head = {
        "written": f"written to {worlds_path}",
        "flagged": f"written to {worlds_path}, with flags: the task is blocked until they are resolved",
        "stopped": "STOPPED: nothing written",
        "infra": "INFRA: nothing written (the env failed; run the gate again)",
        "changed": "nothing written: the task or the env changed while the gate ran; run it again",
    }[outcome]
    lines = [f"{result.task}: {head}"]
    if result.hand_infra:
        lines.append(f"  rule 1, hand gates: INFRA: {result.hand_infra}")
    elif result.hand:
        lines.append(f"  rule 1, hand gates on {DEFAULT_WORLD}: {len(result.hand)} problems")
        lines += [f"    {p}" for p in result.hand]
    else:
        lines.append(
            f"  rule 1, hand gates on {DEFAULT_WORLD}: all {result.hand_cases} as expected"
        )
    if not result.hand_infra:
        lines += [f"    ! {w}" for w in result.hand_warnings]
    if result.aborted:
        lines.append(f"  rule 2: stopped, the env went down at {result.aborted}")
    usable = result.usable
    stopped = [w for w in result.worlds if w.stops or w.errors]
    left_out: dict[str, list[str]] = {}
    for w in result.worlds:
        if not w.use and w.why:
            left_out.setdefault("; ".join(w.why), []).append(w.world)
    done = [w.world for w in usable if w.already_done]
    lines.append(
        f"  rule 2: {len(result.worlds)} worlds checked, {len(usable)} used, "
        f"{sum(len(v) for v in left_out.values())} left out, {len(stopped)} stopped, "
        f"{len(done)} already done"
    )
    for why, names in left_out.items():
        lines.append(f"    left out ({len(names)}): {why}: {', '.join(names)}")
    if done:
        lines.append(
            f"    ! already done (the untouched world PASSes), used ({len(done)}): {', '.join(done)}"
        )
    if usable and len(done) == len(usable):
        lines.append(
            "    ! every usable world is already done: the task asks for no change anywhere. Check "
            "that this is meant; otherwise the verifier should name what a world lacks with a setup "
            "error"
        )
    for w in stopped:
        lines.append(f"    {w.world}: {w.describe()}")
    for w in result.worlds:
        if w.infra:
            lines.append(f"    {w.world}: {w.describe()}")
    if result.wrongs:
        counts = ", ".join(f"{t} {sum(t in w.traps for w in usable)}" for t in result.wrongs)
        lines.append(f"  traps (used worlds that have them): {counts}")
    else:
        lines.append("  traps: the task has no wrong solutions")
    lines += [f"  rule 3, FLAG: {f}" for f in result.flags] or ["  rule 3: no flags"]
    lines.append(f"  rule 4: {result.rule4}" if result.rule4 else f"  rule 4: {len(usable)} usable")
    return lines


# --- worlds.json -----------------------------------------------------------------------------------


def inputs(task: Task, root: Path = ROOT) -> dict[str, str]:
    """What a task's gate result depends on: `from` in worlds.json. A GateError when one can't be read."""
    out = {
        "task": _or_error(lambda: task_hash(task.dir), "task.yaml and verifier.py"),
        "gates": _file_hash(task.dir / "gates.json"),
        "solution": _file_hash(task.dir / SOLUTION_FILE),
        "verify": files_hash(["src/sims/verify"], root),
        "env": verdict_hash(task.env, root),
    }
    for key, value in out.items():
        if value is None:
            raise GateError(f"{task.id}: cannot hash {INPUTS[key]} (git cannot list it)")
    return out  # type: ignore[return-value]


def render_worlds(result: GateResult) -> str:
    """worlds.json's text: fixed key order, sorted, no time stamps, one line per world (readable diffs)."""
    usable = result.usable
    head = {
        "about": ABOUT,
        "v": GATE_VERSION,
        "task": result.task,
        "from": result.inputs,
        "wrongs": sorted(result.wrongs),
        "usable": len(usable),
        "traps": {t: sum(t in w.traps for w in usable) for t in sorted(result.wrongs)},
        "alreadyDone": sum(w.already_done for w in usable),
        "flags": result.flags,
    }
    rows = []
    for w in sorted(result.worlds, key=lambda w: w.world):
        entry: dict[str, Any] = (
            {"use": True, "traps": sorted(w.traps)} if w.use else {"use": False, "why": w.why}
        )
        if w.use and w.already_done:
            entry["alreadyDone"] = True  # only when true: most worlds' lines stay short
        rows.append(f"    {json.dumps(w.world)}: {json.dumps(entry, ensure_ascii=False)}")
    text = json.dumps(head, indent=2, ensure_ascii=False)
    return text[: -len("\n}")] + ',\n  "worlds": {\n' + ",\n".join(rows) + "\n  }\n}\n"


def write_worlds(task: Task, result: GateResult) -> Path | None:
    """Saves worlds.json when the outcome allows it; the path, or None when nothing was written."""
    if result.outcome not in ("written", "flagged"):
        return None
    path = task.dir / WORLDS_FILE
    path.write_text(render_worlds(result), encoding="utf-8")
    return path


def read_worlds(task: Task) -> dict[str, Any]:
    file = task.dir / WORLDS_FILE
    if not file.is_file():
        raise GateError(f"{task.id}: no {WORLDS_FILE}")
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except ValueError as err:
        raise GateError(f"{task.id}: {WORLDS_FILE} is not JSON: {err}") from err
    if not isinstance(data, dict):
        raise GateError(f"{task.id}: {WORLDS_FILE} is not an object")
    return data


def stale(task: Task, root: Path = ROOT) -> list[str]:
    """Why the task's worlds.json is out of date (it is missing, or what it was computed from changed);
    empty when it is fresh."""
    try:
        data = read_worlds(task)
    except GateError as err:
        return [str(err).removeprefix(f"{task.id}: ")]
    if data.get("v") != GATE_VERSION:
        return [f"written by gate version {data.get('v')}, the gate is version {GATE_VERSION}"]
    try:
        now = inputs(task, root)
    except GateError as err:
        return [str(err).removeprefix(f"{task.id}: ")]
    was = data.get("from") if isinstance(data.get("from"), dict) else {}
    return [f"{INPUTS[key]} changed" for key in INPUTS if was.get(key) != now[key]]


@dataclass(frozen=True)
class PlanWorlds:
    """What a batch takes from a fresh worlds.json."""

    usable: tuple[str, ...]
    traps: Mapping[str, tuple[str, ...]]  # world -> its traps
    hash: str  # sha256 of the file, recorded in batch.json
    already_done: frozenset[str] = frozenset()  # usable worlds whose untouched state already PASSes


def plan_worlds(task: Task, root: Path = ROOT) -> PlanWorlds:
    """The task's usable worlds and their traps; a GateError when worlds.json is missing, stale or
    flagged (a flag blocks the task: owner, 2026-12-11)."""
    reasons = stale(task, root)
    if reasons:
        raise GateError(f"{task.id}: {WORLDS_FILE} is out of date: {'; '.join(reasons)}")
    data = read_worlds(task)
    if data.get("flags"):
        raise GateError(f"{task.id}: {WORLDS_FILE} has flags for review: {data['flags'][0]}")
    worlds = data.get("worlds") if isinstance(data.get("worlds"), dict) else {}
    usable = tuple(sorted(w for w, e in worlds.items() if isinstance(e, dict) and e.get("use")))
    if not usable:
        raise GateError(f"{task.id}: {WORLDS_FILE} has no usable world")
    return PlanWorlds(
        usable=usable,
        traps={w: tuple(worlds[w].get("traps") or ()) for w in usable},
        already_done=frozenset(w for w in usable if worlds[w].get("alreadyDone")),
        hash=worlds_hash(task) or "",
    )


def worlds_hash(task: Task) -> str | None:
    """sha256 of the task's worlds.json as it is on disk (a batch records it); None when there is none."""
    path = task.dir / WORLDS_FILE
    return _file_hash(path) if path.is_file() else None


# --- helpers ---------------------------------------------------------------------------------------


def _setup(verdict: Mapping[str, Any]) -> list[str]:
    return [r for r in verdict.get("reasons") or [] if r.startswith(SETUP)]


def _file_hash(path: Path) -> str:
    if not path.is_file():
        raise GateError(f"{_where(path.parent)}/{path.name}: not found")
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def _or_error(make: Callable[[], str], what: str) -> str:
    try:
        return make()
    except TaskError as err:
        raise GateError(f"cannot hash {what}: {err}") from err


def _raised(err: BaseException) -> str:
    """`ZeroDivisionError: division by zero (solution.py line 12)`: the error and where in solution.py."""
    where = ""
    for frame in reversed(traceback.extract_tb(err.__traceback__)):
        if frame.filename.endswith(SOLUTION_FILE):
            where = f" ({SOLUTION_FILE} line {frame.lineno})"
            break
    message = str(err)
    return f"{type(err).__name__}{': ' + message if message else ''}{where}"


def _where(task_dir: Path) -> str:
    return f"tasks/{task_dir.parent.name}/{task_dir.name}"


# --- foundry gate ----------------------------------------------------------------------------------

# exit codes: worst first (src/foundry/cli.py); 4 (a named stack is busy) is stacks.BUSY_EXIT
EXIT_NOT_STARTED, EXIT_STOPPED, EXIT_INFRA = 1, 2, 3
HEALTH_WAIT_S = 30.0
OUTCOME_EXIT = {
    "written": 0,
    "flagged": EXIT_STOPPED,
    "stopped": EXIT_STOPPED,
    "changed": EXIT_STOPPED,
    "infra": EXIT_INFRA,
}


def run_gate(
    task_ids: Sequence[str],
    *,
    stack_name: str | None = None,
    root: Path = ROOT,
    say: Say = print,
) -> int:
    """`uv run foundry gate`: each task checked and its worlds.json written, one pooled stack per env
    held for all of that env's tasks. The exit code: 0 all written, 2 one stopped or flagged, 3 INFRA,
    1 could not start, 4 the named stack is busy."""
    started = time.monotonic()
    try:
        tasks = [load_task(t, root) for t in task_ids]
        for task in tasks:
            for name in ("gates.json", SOLUTION_FILE):
                if not (task.dir / name).is_file():
                    raise GateError(f"{task.id}: no {name} (a task needs both before its gate)")
        solutions = {task.id: load_solution(task) for task in tasks}
        envs = sorted({task.env for task in tasks})
        if stack_name and len(envs) > 1:
            raise GateError(f"--stack names one stack; these tasks are in {', '.join(envs)}")
    except (TaskError, GateError) as err:
        say(f"foundry gate: {err}")
        return EXIT_NOT_STARTED

    worst = 0
    for env in envs:
        lock: stacks.StackLock | None = None
        doors: EnvDoors | None = None
        try:
            if stack_name:
                stack = stacks.parse_stack(stack_name, env)
                lock = stacks.StackLock(stack, root).acquire()
                stacks.check_env_code(stack, root, say)
                stacks.remove_leftovers(stack)
            else:
                stack, lock = stacks.claim(env, root=root, say=say)
            doors = EnvDoors.for_stack(env, stack.name, stacks.published_ports(stack, root), root)
            health = _wait_healthy(doors)
            if not health.ok:
                raise ControlError(f"{stack.name} is unhealthy: {describe_health(health)}")
            worlds = world_names(env, root)
            say(f"{env}: on {stack.name}, {len(worlds)} worlds")
            for task in (t for t in tasks if t.env == env):
                code = _gate_one(task, doors, solutions[task.id], worlds, root, say)
                worst = max(worst, code, key=_severity)
        except stacks.StackBusy as err:
            say(f"foundry gate: {err}")
            return stacks.BUSY_EXIT
        except (stacks.StackError, ControlError, GateError) as err:
            say(f"foundry gate: {err}")
            return EXIT_NOT_STARTED
        finally:
            if doors is not None:
                with suppress(ControlError):
                    doors.reset(DEFAULT_WORLD)  # leave the stack as a new one starts
            if lock is not None:
                lock.release()
    say(f"done in {time.monotonic() - started:.0f} s")
    return worst


def _gate_one(
    task: Task, doors: EnvDoors, solution: Solution, worlds: Sequence[str], root: Path, say: Say
) -> int:
    started = time.monotonic()
    try:
        result = check_task(
            task,
            doors,
            lambda t, clock: open_toolbox(doors.mcp_url, t, clock),
            worlds=worlds,
            solution=solution,
            inputs_now=lambda: inputs(task, root),
            say=say,
        )
    except GateError as err:
        say(f"{task.id}: {err}")
        return EXIT_NOT_STARTED
    path = write_worlds(task, result)
    where = str(path.relative_to(root)) if path else f"{_where(task.dir)}/{WORLDS_FILE}"
    for line in summary(result, where):
        say(line)
    say(f"  took {time.monotonic() - started:.0f} s")
    return OUTCOME_EXIT[result.outcome]


def _wait_healthy(doors: EnvDoors, wait_s: float = HEALTH_WAIT_S) -> Any:
    """The env's health, waited for: a stack just started answers before its MCP server does (the
    mcp service has no healthcheck for `docker compose up --wait` to wait on)."""
    deadline = time.monotonic() + wait_s
    while True:
        health = doors.health()
        if health.ok or time.monotonic() >= deadline:
            return health
        time.sleep(0.5)


def _severity(code: int) -> int:
    """Which exit code wins when tasks differ: could not start, then stopped, then INFRA, then 0."""
    return {0: 0, EXIT_INFRA: 1, EXIT_STOPPED: 2, EXIT_NOT_STARTED: 3}.get(code, 4)
