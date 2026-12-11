"""The gate's rules (src/foundry/gates.py, 3.4d; D16), over fake doors and a fake toolbox.

The fake env is a few tasks per world, in memory; its verifiers are small Python functions that answer as
sims.verify does (`setup error:`, `missing:`, `unexpected:`). Two task shapes: one that completes tasks
by a rule (like todo/001) and one that creates a task, so the gate isn't fitted to todo/001 alone.
`stale()` and `plan_worlds()` run over a small git tree, as they hash files with git.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Self

import httpx
import pytest

from foundry import gates
from foundry.control import ControlError, Health, WorldClock
from foundry.gates import GateError, GateResult, Solution, check_task
from foundry.task import RunSettings, Task, load_task
from foundry.toolbox import ToolboxInfra, ToolNotAllowed

Tasks = dict[int, dict[str, Any]]
Verifier = Callable[[Tasks, Tasks, str], list[str]]

# --- the fake env ------------------------------------------------------------------------------------


@dataclass
class FakeWorld:
    today: str
    tasks: Tasks


def make_worlds(n: int) -> dict[str, FakeWorld]:
    """World i: today is 2027-01-01 + i days.
    - task 1, Home, overdue: open, except when i % 6 == 5 (then the world has nothing to do for demo/001)
    - task 2, Home: due today and open when i is even (the due-today trap), else due in two days
    - task 3, Work, overdue: open when i % 3 != 0 (the any-list trap), else done
    - task 4, Errands, no due date; task 5, Home, overdue but done
    - task 6, Home, "Call the plumber", when i % 7 == 6 (then demo/002 has nothing to do)
    """
    worlds = {}
    for i in range(n):
        today = date(2027, 1, 1) + timedelta(days=i)

        def day(offset: int, today: date = today) -> str:
            return (today + timedelta(days=offset)).isoformat()

        tasks: Tasks = {
            1: {"list": "Home", "title": "Pay rent", "due": day(-3), "done": i % 6 == 5},
            2: {
                "list": "Home",
                "title": "Water the plants",
                "due": day(0) if i % 2 == 0 else day(2),
                "done": False,
            },
            3: {"list": "Work", "title": "Send report", "due": day(-1), "done": i % 3 == 0},
            4: {"list": "Errands", "title": "Buy stamps", "due": None, "done": False},
            5: {"list": "Home", "title": "Fix the door", "due": day(-10), "done": True},
        }
        if i % 7 == 6:
            tasks[6] = {"list": "Home", "title": "Call the plumber", "due": None, "done": False}
        worlds[f"w{i:03d}"] = FakeWorld(today.isoformat(), tasks)
    return worlds


class FakeDoors:
    """Control and the app's API over the in-memory worlds; failures to order."""

    def __init__(self, worlds: dict[str, FakeWorld], verifiers: dict[str, Verifier]) -> None:
        self.worlds, self.verifiers = worlds, verifiers
        self.world = ""
        self.seed: Tasks = {}
        self.state: Tasks = {}
        self.log: list[tuple[str, str]] = []
        self.fail: dict[str, int] = {}  # "reset:w003" or "verify:w003" -> how many times to fail
        self.tool_infra = 0  # how many tool calls answer sims/infra
        self.healthy = True
        self.reported_world: dict[str, str] = {}  # world -> the name its clock gives instead
        self.verdict_clock: dict[str, str] = {}  # world -> the clock its verdicts give instead

    def _maybe_fail(self, key: str) -> None:
        if self.fail.get(key, 0) > 0:
            self.fail[key] -= 1
            raise ControlError(f"{key}: HTTP 500")

    def health(self) -> Health:
        return Health(ok=self.healthy, services={"db": "ok" if self.healthy else "down"})

    def reset(self, world: str = "w000") -> dict[str, Any]:
        self._maybe_fail(f"reset:{world}")
        self.world = world
        self.seed = deepcopy(self.worlds[world].tasks)
        self.state = deepcopy(self.seed)
        self.log.append(("reset", world))
        return {"status": "reset", "world": world, "now": f"{self.worlds[world].today}T10:00:00"}

    def world_clock(self) -> WorldClock:
        today = self.worlds[self.world].today
        return WorldClock(today, "10:00:00", self.reported_world.get(self.world, self.world))

    def verify(self, task_id: str) -> dict[str, Any]:
        self._maybe_fail(f"verify:{self.world}")
        today = self.worlds[self.world].today
        reasons = self.verifiers[task_id](self.seed, self.state, today)
        clock = self.verdict_clock.get(self.world, f"{today}T10:00:00")
        self.log.append(("verify", self.world))
        return {
            "task": task_id,
            "passed": not reasons,
            "reasons": reasons,
            "warnings": [],
            "details": {"clock": clock, "today": today},
        }

    def backend(self, method: str, path: str, body: Any = None) -> httpx.Response:
        found = re.fullmatch(r"/tasks/(\d+)/complete", path)
        assert method == "POST" and found, (method, path)
        self.state[int(found[1])]["done"] = True
        return httpx.Response(200, json={})


class FakeTools:
    """The toolbox over the fake env: the task's allowlist, `calls`, `infra`, `refused`."""

    def __init__(self, doors: FakeDoors, task: Task, clock: WorldClock) -> None:
        self.doors = doors
        self.allowed = {t.removeprefix(f"{task.env}__") for t in task.tools}
        self.today = date.fromisoformat(clock.today)
        self.calls: list[str] = []
        self.infra: ToolboxInfra | None = None
        self.refused: list[str] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def _call(self, name: str) -> None:
        if name not in self.allowed:
            self.refused.append(name)
            raise ToolNotAllowed(name)
        if self.doors.tool_infra > 0:
            self.doors.tool_infra -= 1
            self.infra = ToolboxInfra("backend_error", f"{name}: HTTP 500")
            raise self.infra
        self.calls.append(name)

    def list_tasks(self, list: str | None = None, done: bool | None = None) -> dict[str, Any]:
        self._call("list_tasks")
        rows = [
            {
                "id": i,
                "list": t["list"],
                "title": t["title"],
                "due_date": t["due"],
                "done": t["done"],
            }
            for i, t in sorted(self.doors.state.items())
            if (list is None or t["list"] == list) and (done is None or t["done"] == done)
        ]
        return {"today": self.today.isoformat(), "tasks": rows}

    def complete_task(self, task_id: int) -> dict[str, Any]:
        self._call("complete_task")
        self.doors.state[task_id]["done"] = True
        return {"id": task_id, "done": True}

    def create_task(self, title: str, list: str) -> dict[str, Any]:
        self._call("create_task")
        new = max(self.doors.state) + 1
        self.doors.state[new] = {"list": list, "title": title, "due": None, "done": False}
        return {"id": new}

    def delete_task(self, task_id: int) -> dict[str, Any]:
        self._call("delete_task")
        del self.doors.state[task_id]
        return {}


def toolbox_for(doors: FakeDoors) -> gates.OpenToolbox:
    return lambda task, clock: FakeTools(doors, task, clock)


# --- verifiers, as sims.verify would answer ----------------------------------------------------------


def diff(seed: Tasks, now: Tasks, expected: Tasks, targets: set[int]) -> list[str]:
    reasons = []
    for i in sorted(set(seed) | set(now) | set(expected)):
        if expected.get(i) == now.get(i):
            continue
        if i in targets:
            reasons.append(f"missing: tasks {i}")
        elif i not in seed:
            reasons.append(f"unexpected: tasks {i} was created")
        else:
            reasons.append(f"unexpected: tasks {i}")
    return reasons


def overdue_home(*, due_today_counts: bool = False, setup: bool = True) -> Verifier:
    """demo/001: complete every overdue open Home task. `due_today_counts` is the deliberate mistake;
    `setup=False` forgets the setup error when there is nothing to do."""

    def verify(seed: Tasks, now: Tasks, today: str) -> list[str]:
        targets = {
            i
            for i, t in seed.items()
            if t["list"] == "Home"
            and not t["done"]
            and t["due"]
            and (t["due"] < today or (due_today_counts and t["due"] == today))
        }
        reasons = ["setup error: no overdue open Home task"] if setup and not targets else []
        expected = deepcopy(seed)
        for i in targets:
            expected[i]["done"] = True
        return reasons + diff(seed, now, expected, targets)

    return verify


def plumber(seed: Tasks, now: Tasks, today: str) -> list[str]:
    """demo/002: add "Call the plumber" to Home, once."""
    if any(t["title"] == "Call the plumber" for t in seed.values()):
        return ["setup error: the world already has a plumber task"]
    made = [
        i
        for i in now
        if i not in seed and now[i]["title"] == "Call the plumber" and now[i]["list"] == "Home"
    ]
    expected = deepcopy(seed)
    if made:
        expected[made[0]] = now[made[0]]
    reasons = [] if made else ["missing: no new tasks row titled 'Call the plumber' in Home"]
    return reasons + diff(seed, now, expected, set())


# --- solutions ---------------------------------------------------------------------------------------


def _complete_due(tools: Any, rows: list[dict[str, Any]], *, today_too: bool = False) -> None:
    today = tools.today.isoformat()
    for t in rows:
        if t["due_date"] and (t["due_date"] < today or (today_too and t["due_date"] == today)):
            tools.complete_task(task_id=t["id"])


def solve_001(tools: Any) -> None:
    _complete_due(tools, tools.list_tasks(list="Home", done=False)["tasks"])


def wrong_due_today_counts(tools: Any) -> None:
    _complete_due(tools, tools.list_tasks(list="Home", done=False)["tasks"], today_too=True)


def wrong_any_list(tools: Any) -> None:
    _complete_due(tools, tools.list_tasks(done=False)["tasks"])


SOLUTION_001 = Solution(
    solve=solve_001,
    wrongs={"any_list": wrong_any_list, "due_today_counts": wrong_due_today_counts},
)


def solve_002(tools: Any) -> None:
    tools.create_task(title="Call the plumber", list="Home")


def wrong_errands(tools: Any) -> None:
    tools.create_task(title="Call the plumber", list="Errands")


def wrong_twice(tools: Any) -> None:
    solve_002(tools)
    solve_002(tools)


SOLUTION_002 = Solution(solve=solve_002, wrongs={"errands": wrong_errands, "twice": wrong_twice})

INPUTS = {
    "task": "sha256:t",
    "gates": "sha256:g",
    "solution": "sha256:s",
    "verify": "v",
    "env": "e",
}

# --- running the gate ----------------------------------------------------------------------------------


def make_task(tmp_path: Path, number: str, tools: tuple[str, ...], hand: dict[str, Any]) -> Task:
    folder = tmp_path / "tasks" / "demo" / number
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "gates.json").write_text(json.dumps(hand))
    return Task(
        id=f"demo/{number}",
        env="demo",
        prompt="p",
        doors=("mcp",),
        tools=tuple(f"demo__{t}" for t in tools),
        run=RunSettings(defer=True, max_tool_rounds=10),
        tags=(),
        dir=folder,
        hash="sha256:t",
    )


# w000: task 1 overdue in Home, task 2 due today in Home
HAND_001 = {
    "correct": [{"name": "completes-1", "steps": [["POST", "/tasks/1/complete"]]}],
    "near_misses": [
        {
            "name": "also-due-today",
            "steps": [["POST", "/tasks/1/complete"], ["POST", "/tasks/2/complete"]],
            "expect_reason": "unexpected: tasks 2",
        }
    ],
}


@pytest.fixture
def task_001(tmp_path: Path) -> Task:
    return make_task(tmp_path, "001", ("list_tasks", "complete_task"), HAND_001)


@pytest.fixture
def task_002(tmp_path: Path) -> Task:
    return make_task(tmp_path, "002", ("create_task",), {})


def gate(
    task: Task,
    verifier: Verifier,
    *,
    n: int = 14,
    solution: Solution = SOLUTION_001,
    doors: FakeDoors | None = None,
    inputs_now: Callable[[], dict[str, str]] = lambda: dict(INPUTS),
) -> tuple[GateResult, FakeDoors, list[str]]:
    doors = doors or FakeDoors(make_worlds(n), {})
    doors.verifiers[task.id] = verifier
    said: list[str] = []
    result = check_task(
        task,
        doors,  # type: ignore[arg-type]
        toolbox_for(doors),
        worlds=sorted(doors.worlds),
        solution=solution,
        inputs_now=inputs_now,
        say=said.append,
    )
    return result, doors, said


def by_world(result: GateResult) -> dict[str, gates.WorldResult]:
    return {w.world: w for w in result.worlds}


# --- rule 2 and 3: worlds used, left out, and their traps -------------------------------------------


def test_each_world_is_used_with_the_traps_its_wrong_solutions_find(task_001: Task) -> None:
    result, _, _ = gate(task_001, overdue_home())
    assert result.outcome == "written" and not result.hand
    worlds = by_world(result)
    for i in range(14):
        w = worlds[f"w{i:03d}"]
        if i % 6 == 5:
            assert not w.use and w.why == ["setup error: no overdue open Home task"], w
            continue
        expected = (["any_list"] if i % 3 else []) + (["due_today_counts"] if i % 2 == 0 else [])
        assert w.use and w.traps == expected and not w.stops, w
    assert len(result.usable) == 12
    assert result.flags == [] and result.rule4 is None


def test_a_world_left_out_runs_no_wrong_solution(task_001: Task) -> None:
    _, doors, _ = gate(task_001, overdue_home())
    assert doors.log.count(("reset", "w005")) == 1, "only the reference's run"
    assert doors.log.count(("reset", "w004")) == 3, "the reference's run and one per wrong solution"
    assert doors.log.count(("verify", "w004")) == 4, "untouched, reference, two wrong solutions"


def test_a_task_that_creates_is_gated_the_same_way(task_002: Task) -> None:
    result, _, _ = gate(task_002, plumber, solution=SOLUTION_002)
    assert result.outcome == "written"
    worlds = by_world(result)
    assert [w for w, r in worlds.items() if not r.use] == ["w006", "w013"]
    assert worlds["w006"].why == ["setup error: the world already has a plumber task"]
    assert all(r.traps == ["errands", "twice"] for r in worlds.values() if r.use)


# --- rule 2: what stops the gate ------------------------------------------------------------------------


def test_a_verifier_counting_due_today_is_stopped_on_the_worlds_with_a_home_task_due_today(
    task_001: Task,
) -> None:
    """3.4d's check: a deliberately wrong verifier. Rule 2 stops it on exactly the worlds that show the
    mistake; rule 1 (the hand gates) also catches it, and the two are reported apart."""
    result, _, _ = gate(task_001, overdue_home(due_today_counts=True))
    assert result.outcome == "stopped"
    stopped = sorted(w.world for w in result.worlds if w.stops)
    assert stopped == [f"w{i:03d}" for i in range(14) if i % 2 == 0]
    assert by_world(result)["w000"].stops == ["the reference FAILs: ['missing: tasks 2']"]
    assert result.hand == [
        "correct:completes-1: should PASS, FAILed: ['missing: tasks 2']",
        (
            "miss:also-due-today: a near miss PASSed: "
            "[['POST', '/tasks/1/complete'], ['POST', '/tasks/2/complete']]"
        ),
    ]
    lines = gates.summary(result, "tasks/demo/001/worlds.json")
    assert lines[0] == "demo/001: STOPPED: nothing written"
    assert "  rule 1, hand gates on w000: 2 problems" in lines
    assert any(line.startswith("    w000: STOP: the reference FAILs") for line in lines)
    assert gates.write_worlds(task_001, result) is None
    assert not (task_001.dir / "worlds.json").exists()


def test_an_untouched_world_that_passes_is_used_as_already_done_with_a_warning(
    task_001: Task,
) -> None:
    """Owner, 2026-12-11 (D8): a task may be already done on a world; used, and said."""
    result, _, said = gate(task_001, overdue_home(setup=False))
    assert result.outcome == "written"
    worlds = by_world(result)
    done = sorted(w.world for w in result.worlds if w.already_done)
    assert done == ["w005", "w011"]
    # used, and the wrong solutions ran on them: any_list completes the open Work task
    assert worlds["w005"].use and worlds["w005"].traps == ["any_list"] and not worlds["w005"].stops
    assert "  w005: used, already done, traps: any_list" in said
    assert len(result.usable) == 14
    lines = gates.summary(result, "tasks/demo/001/worlds.json")
    assert lines[0] == "demo/001: written to tasks/demo/001/worlds.json"
    assert any(line.endswith("0 stopped, 2 already done") for line in lines)
    assert "    ! already done (the untouched world PASSes), used (2): w005, w011" in lines
    assert not any("every usable world is already done" in line for line in lines)
    data = json.loads(gates.render_worlds(result))
    assert data["alreadyDone"] == 2
    assert data["worlds"]["w005"] == {"use": True, "traps": ["any_list"], "alreadyDone": True}
    assert data["worlds"]["w000"] == {"use": True, "traps": ["due_today_counts"]}


def test_a_task_already_done_everywhere_is_written_with_a_louder_warning(tmp_path: Path) -> None:
    """A task whose right answer is to change nothing: the untouched w000 PASSes too (rule 1 warns)."""
    task = make_task(tmp_path, "003", ("list_tasks", "complete_task"), {})

    def nothing_changes(seed: Tasks, now: Tasks, _today: str) -> list[str]:
        return diff(seed, now, seed, set())

    def look_only(tools: Any) -> None:
        tools.list_tasks()

    solution = Solution(solve=look_only, wrongs={"completes": solve_001})
    result, _, said = gate(task, nothing_changes, solution=solution)
    assert result.outcome == "written" and result.hand == []
    assert result.hand_warnings == [f"start: {gates.ALREADY_DONE_W000}"]
    assert f"  ! start: {gates.ALREADY_DONE_W000}" in said
    assert len(result.usable) == 14 and all(w.already_done for w in result.usable)
    # the wrong solution still FAILs where there is something to complete: no flag
    assert result.flags == []
    lines = gates.summary(result, "tasks/demo/003/worlds.json")
    assert "  rule 1, hand gates on w000: all 1 as expected" in lines
    assert f"    ! start: {gates.ALREADY_DONE_W000}" in lines
    assert any(line.startswith("    ! every usable world is already done") for line in lines)


def test_an_untouched_w000_that_passes_is_a_hand_gate_warning_not_a_problem(
    task_001: Task,
) -> None:
    worlds = make_worlds(14)
    worlds["w000"] = deepcopy(worlds["w005"])  # task 1 already done: nothing to do on w000
    result, _, _ = gate(task_001, overdue_home(setup=False), doors=FakeDoors(worlds, {}))
    assert result.hand == [] and result.outcome == "written"
    assert result.hand_warnings == [f"start: {gates.ALREADY_DONE_W000}"]
    assert by_world(result)["w000"].already_done


def test_an_untouched_world_that_passes_still_stops_when_the_reference_fails(
    task_001: Task,
) -> None:
    """Already done, but the reference changes something it shouldn't: the reference is wrong."""
    sloppy = Solution(solve=wrong_any_list, wrongs={})
    result, _, _ = gate(task_001, overdue_home(setup=False), solution=sloppy)
    w = by_world(result)["w005"]
    assert result.outcome == "stopped"
    assert w.stops == ["the reference FAILs: ['unexpected: tasks 3']"]
    assert not w.use and not w.already_done


def test_an_untouched_world_that_passes_still_stops_when_the_setup_errors_differ(
    task_001: Task,
) -> None:
    def setup_after_a_change(seed: Tasks, now: Tasks, _today: str) -> list[str]:
        return ["setup error: changed"] if now != seed else []

    result, _, _ = gate(task_001, setup_after_a_change)
    w = by_world(result)["w000"]
    assert result.outcome == "stopped" and not w.already_done
    assert w.stops[0].startswith("the setup errors differ before and after the reference")


def test_setup_errors_that_depend_on_the_end_state_stop_the_gate(task_001: Task) -> None:
    def from_the_end_state(seed: Tasks, now: Tasks, today: str) -> list[str]:
        open_overdue = [
            t
            for t in now.values()
            if t["list"] == "Home" and not t["done"] and t["due"] and t["due"] < today
        ]
        setup = [] if open_overdue else ["setup error: nothing to do"]
        return setup + overdue_home(setup=False)(seed, now, today)

    result, _, _ = gate(task_001, from_the_end_state)
    w = by_world(result)["w000"]
    assert w.stops and w.stops[0].startswith("the setup errors differ before and after")


def test_a_reference_failing_with_a_setup_error_and_more_stops_the_gate(task_001: Task) -> None:
    def also_unexpected(seed: Tasks, now: Tasks, today: str) -> list[str]:
        reasons = overdue_home()(seed, now, today)
        return reasons + (
            ["unexpected: tasks 9"] if any(r.startswith("setup") for r in reasons) else []
        )

    result, _, _ = gate(task_001, also_unexpected)
    w = by_world(result)["w005"]
    assert not w.use and not w.why
    assert w.stops == ["the reference FAILs: ['unexpected: tasks 9']"]


def test_a_wrong_solution_failing_with_a_setup_error_stops_the_gate(task_001: Task) -> None:
    def work_done_is_setup(seed: Tasks, now: Tasks, today: str) -> list[str]:
        if not seed[3]["done"] and now[3]["done"]:
            return ["setup error: confused"]
        return overdue_home()(seed, now, today)

    result, _, _ = gate(task_001, work_done_is_setup)
    w = by_world(result)["w001"]
    assert not w.use and w.traps == []
    assert w.stops == ["wrong_any_list FAILs with a setup error: ['setup error: confused']"]


# --- rule 3 and 4 ---------------------------------------------------------------------------------------


def test_a_wrong_solution_that_passes_everywhere_is_flagged_and_still_written(
    task_001: Task,
) -> None:
    solution = Solution(solve=solve_001, wrongs={**SOLUTION_001.wrongs, "same": solve_001})
    result, _, _ = gate(task_001, overdue_home(), solution=solution)
    assert result.outcome == "flagged"
    assert result.flags == [
        (
            "wrong_same PASSes on every usable world: either it isn't really wrong, or the verifier is "
            "too loose"
        )
    ]
    path = gates.write_worlds(task_001, result)
    assert path and json.loads(path.read_text())["flags"] == result.flags


def test_fewer_than_ten_usable_worlds_stop_the_gate(task_001: Task) -> None:
    result, _, _ = gate(task_001, overdue_home(), n=11)  # w005 is left out: 10 usable
    assert result.outcome == "written" and len(result.usable) == 10
    result, _, _ = gate(task_001, overdue_home(), n=10)  # 9 usable
    assert result.outcome == "stopped"
    assert result.rule4 == "9 usable worlds; a task needs at least 10"


# --- solutions that don't run as written ---------------------------------------------------------------


def test_a_solution_that_raises_is_an_error_never_a_trap(task_001: Task) -> None:
    def wrong_broken(tools: Any) -> None:
        tools.list_tasks()
        raise ZeroDivisionError("division by zero")

    solution = Solution(solve=solve_001, wrongs={"broken": wrong_broken})
    result, _, _ = gate(task_001, overdue_home())
    result, _, _ = gate(task_001, overdue_home(), solution=solution)
    assert result.outcome == "stopped"
    w = by_world(result)["w000"]
    assert not w.use and w.traps == []
    assert w.errors == ["wrong_broken raised ZeroDivisionError: division by zero"]


def test_a_tool_outside_the_task_is_an_error_even_when_the_solution_catches_it(
    task_001: Task,
) -> None:
    def wrong_sneaky(tools: Any) -> None:
        try:
            tools.delete_task(task_id=1)
        except ToolNotAllowed:
            pass

    solution = Solution(solve=solve_001, wrongs={"sneaky": wrong_sneaky})
    result, _, _ = gate(task_001, overdue_home(), solution=solution)
    assert by_world(result)["w000"].errors == [
        "wrong_sneaky called tools outside the task's: delete_task"
    ]


def test_a_reference_that_raises_stops_the_world(task_001: Task) -> None:
    def solve_badly(tools: Any) -> None:
        tools.list_tasks()["nope"]

    result, _, _ = gate(task_001, overdue_home(), solution=Solution(solve_badly, {}))
    assert all(w.errors == ["solve raised KeyError: 'nope'"] for w in result.worlds)
    assert result.outcome == "stopped"


# --- INFRA ------------------------------------------------------------------------------------------


def test_one_infra_is_retried_and_changes_nothing(task_001: Task) -> None:
    doors = FakeDoors(make_worlds(14), {})
    doors.fail["verify:w003"] = 1
    doors.tool_infra = 1
    result, _, said = gate(task_001, overdue_home(), doors=doors)
    assert result.outcome == "written"
    assert by_world(result)["w003"].use
    assert sum("INFRA, retrying once" in line for line in said) == 2


def test_infra_twice_is_infra_and_nothing_is_written(task_001: Task) -> None:
    doors = FakeDoors(make_worlds(14), {})
    doors.fail["verify:w003"] = 2
    result, _, _ = gate(task_001, overdue_home(), doors=doors)
    assert by_world(result)["w003"].infra == ["verify:w003: HTTP 500"]
    assert result.outcome == "infra"
    assert gates.write_worlds(task_001, result) is None
    assert len(result.worlds) == 14, "a healthy env: the other worlds are still checked"


def test_an_env_that_goes_down_stops_the_task(task_001: Task) -> None:
    doors = FakeDoors(make_worlds(14), {})
    doors.fail["reset:w003"] = 2
    doors.healthy = False
    result, _, _ = gate(task_001, overdue_home(), doors=doors)
    assert result.outcome == "infra"
    assert result.aborted and result.aborted.startswith("w003: reset:w003: HTTP 500")
    assert [w.world for w in result.worlds] == ["w000", "w001", "w002"]
    assert result.rule4 is None and result.flags == [], "rules 3 and 4 aren't judged on a part"


def test_a_clock_from_another_world_is_infra(task_001: Task) -> None:
    doors = FakeDoors(make_worlds(14), {})
    doors.reported_world["w004"] = "w000"
    doors.verdict_clock["w006"] = "2020-01-01T10:00:00"
    result, _, _ = gate(task_001, overdue_home(), doors=doors)
    worlds = by_world(result)
    assert worlds["w004"].infra == ["the app reports world w000, reset to w004"]
    assert worlds["w006"].infra[0].startswith("clock: run stamped 2027-01-07T10:00:00")
    assert result.outcome == "infra"


def test_a_door_failing_in_the_hand_gates_is_infra(task_001: Task) -> None:
    doors = FakeDoors(make_worlds(14), {})
    doors.fail["reset:w000"] = 1
    result, _, _ = gate(task_001, overdue_home(), doors=doors)
    assert result.hand_infra == "reset:w000: HTTP 500"
    assert result.outcome == "infra"


# --- worlds.json ---------------------------------------------------------------------------------------


def test_worlds_json_is_the_same_bytes_every_time_one_line_per_world(task_001: Task) -> None:
    first, _, _ = gate(task_001, overdue_home())
    second, _, _ = gate(task_001, overdue_home())
    text = gates.render_worlds(first)
    assert text == gates.render_worlds(second)
    data = json.loads(text)
    assert list(data) == [
        "about",
        "v",
        "task",
        "from",
        "wrongs",
        "usable",
        "traps",
        "alreadyDone",
        "flags",
        "worlds",
    ]
    assert data["from"] == INPUTS and data["v"] == gates.GATE_VERSION
    assert data["usable"] == 12 and data["traps"] == {"any_list": 7, "due_today_counts": 7}
    assert data["alreadyDone"] == 0
    assert data["worlds"]["w000"] == {"use": True, "traps": ["due_today_counts"]}
    assert data["worlds"]["w005"] == {
        "use": False,
        "why": ["setup error: no overdue open Home task"],
    }
    assert '    "w001": {"use": true, "traps": ["any_list"]},' in text.splitlines()


def test_nothing_is_written_when_the_inputs_change_while_the_gate_runs(task_001: Task) -> None:
    answers = iter([dict(INPUTS), {**INPUTS, "solution": "sha256:edited"}])
    result, _, _ = gate(task_001, overdue_home(), inputs_now=lambda: next(answers))
    assert result.changed and result.outcome == "changed"
    assert gates.write_worlds(task_001, result) is None


# --- solution.py --------------------------------------------------------------------------------------


def test_a_solution_file_gives_solve_and_its_wrong_solutions_by_trap(task_001: Task) -> None:
    (task_001.dir / "solution.py").write_text(
        "def solve(tools): pass\n"
        "def wrong_b(tools): pass\n"
        "def wrong_a(tools): pass\n"
        "def helper(tools): pass\n"
    )
    loaded = gates.load_solution(task_001)
    assert list(loaded.wrongs) == ["a", "b"]


@pytest.mark.parametrize(
    ("text", "says"),
    [
        (None, "solution.py: not found"),
        ("def wrong_a(tools): pass\n", r"has no solve\(tools\)"),
        ("def solve(tools): pass\ndef wrong_(tools): pass\n", "needs the trap's name"),
        ("import nothing_here\n", "does not import: ModuleNotFoundError"),
    ],
)
def test_a_bad_solution_file_is_a_gate_error(task_001: Task, text: str | None, says: str) -> None:
    if text is not None:
        (task_001.dir / "solution.py").write_text(text)
    with pytest.raises(GateError, match=says):
        gates.load_solution(task_001)


def test_an_error_names_the_line_in_solution_py(task_001: Task) -> None:
    (task_001.dir / "solution.py").write_text("def solve(tools):\n    return 1 / 0\n")
    loaded = gates.load_solution(task_001)
    result, _, _ = gate(task_001, overdue_home(), n=1, solution=loaded)
    assert result.worlds[0].errors == [
        "solve raised ZeroDivisionError: division by zero (solution.py line 2)"
    ]


# --- stale() and plan_worlds(), over a git tree ------------------------------------------------------


TREE = {
    "envs/demo/worlds/w000.sql": "w000",
    "envs/demo/worlds/w001.sql": "w001",
    "envs/demo/worlds/generate.py": "rules",
    "envs/demo/db/schema.sql": "schema",
    "src/sims/verify/world.py": "library",
    "tasks/demo/001/task.yaml": (
        "id: demo/001\nenv: demo\nprompt: p\ndoors: [mcp]\ntools: [demo__list_tasks]\n"
        "run: {defer: true, max_tool_rounds: 10}\ntags: []\n"
    ),
    "tasks/demo/001/verifier.py": "verifier",
    "tasks/demo/001/gates.json": "{}",
    "tasks/demo/001/solution.py": "def solve(tools): pass\n",
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    for name, text in TREE.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    return tmp_path


def written(task: Task, root: Path, *, flags: list[str] | None = None) -> None:
    result = GateResult(
        task=task.id,
        worlds=[
            gates.WorldResult("w000", use=True, traps=["a"], already_done=True),
            gates.WorldResult("w001", why=["setup error: x"]),
        ],
        wrongs=["a"],
        flags=flags or [],
        inputs=gates.inputs(task, root),
    )
    gates.write_worlds(task, result)


def test_a_fresh_worlds_json_gives_a_batch_its_usable_worlds(tree: Path) -> None:
    task = load_task("demo/001", tree)
    assert gates.stale(task, tree) == ["no worlds.json"]
    with pytest.raises(GateError, match="worlds.json is out of date: no worlds.json"):
        gates.plan_worlds(task, tree)
    written(task, tree)
    assert gates.stale(task, tree) == []
    planned = gates.plan_worlds(task, tree)
    assert planned.usable == ("w000",) and planned.traps == {"w000": ("a",)}
    assert planned.already_done == frozenset({"w000"})
    assert planned.hash.startswith("sha256:")


@pytest.mark.parametrize(
    ("edit", "reason"),
    [
        ("tasks/demo/001/verifier.py", "task.yaml or verifier.py changed"),
        ("tasks/demo/001/gates.json", "gates.json changed"),
        ("tasks/demo/001/solution.py", "solution.py changed"),
        ("src/sims/verify/world.py", "src/sims/verify changed"),
        (
            "envs/demo/worlds/w001.sql",
            "the env (db, worlds, backend, mcp, control or verify.toml) changed",
        ),
        (
            "envs/demo/db/schema.sql",
            "the env (db, worlds, backend, mcp, control or verify.toml) changed",
        ),
        ("envs/demo/worlds/generate.py", None),
        ("tasks/demo/001/task.md", None),
    ],
)
def test_worlds_json_goes_stale_with_what_it_was_computed_from(
    tree: Path, edit: str, reason: str | None
) -> None:
    task = load_task("demo/001", tree)
    written(task, tree)
    (tree / edit).write_text("edited")
    assert gates.stale(task, tree) == ([reason] if reason else [])


def test_a_worlds_json_from_another_gate_version_is_stale(tree: Path) -> None:
    task = load_task("demo/001", tree)
    written(task, tree)
    file = task.dir / "worlds.json"
    file.write_text(file.read_text().replace(f'"v": {gates.GATE_VERSION}', '"v": 0'))
    assert gates.stale(task, tree) == [
        f"written by gate version 0, the gate is version {gates.GATE_VERSION}"
    ]


def test_a_flag_blocks_the_task_in_batches(tree: Path) -> None:
    """Owner, 2026-12-11: until the flag is resolved and the gate run again."""
    task = load_task("demo/001", tree)
    written(task, tree, flags=["wrong_a PASSes on every usable world: ..."])
    assert gates.stale(task, tree) == []
    with pytest.raises(GateError, match="has flags for review: wrong_a PASSes"):
        gates.plan_worlds(task, tree)
