"""Every task's gates (src/foundry/gates.py, D16): its worlds.json, and its hand gates from gates.json.

A task is accepted only if:
  - its folder is complete: a valid task.yaml (src/foundry/task.py), verifier.py, gates.json,
    solution.py and worlds.json,
  - every date slot in its prompt ({+8d}) is resolved in its verifier and its solutions,
  - its worlds.json is fresh (computed from the files as they are) and meets D16: no flags, at least
    10 usable worlds, every world of the env listed, every world left out for setup errors only,
    `alreadyDone` only on used worlds (`foundry gate` writes it; this check needs no stack),
  - the untouched start state FAILS, or else a warning (the task is already done there, D8: allowed),
  - every "correct" case PASSES (and shows its expect_warning, if given),
  - every "near_misses" case FAILS (with its expect_reason, if given).

Each case: reset to w000, apply its steps through the env's backend API, verify.
Runs on the env's own stack (`docker compose up -d` in envs/<env>), with its ports and token from
envs/<env>/.env. Skipped when that stack is not running, has no .env, or is busy (another foundry run or
gate holds its lock); this session holds the lock while it runs. `foundry gate` runs the same cases.
"""

from __future__ import annotations

import warnings
from functools import cache
from pathlib import Path

import pytest

from foundry import gates, stacks
from foundry.control import ControlError, EnvDoors, describe_health, world_names
from foundry.gates import HandCase, hand_cases, run_case
from foundry.stacks import StackBusy, StackLock
from foundry.task import load_task, task_dirs
from sims.verify.dates import slots

ROOT = Path(__file__).resolve().parents[1]
GATE_FILES = sorted(ROOT.glob("tasks/*/*/gates.json"))


def cases() -> list[object]:
    out = []
    for path in GATE_FILES:
        task = f"{path.parent.parent.name}/{path.parent.name}"
        for case in hand_cases(path.parent):
            out.append(pytest.param(task, case, id=f"{task}:{case.id}"))
    return out


# the locks this session holds, one per env's own stack; the OS frees them when pytest exits
_HELD: dict[str, StackLock] = {}


@cache
def own_doors(env: str) -> EnvDoors | str:
    """The env's own stack's doors, its lock taken; or why the gates can't run on it (a skip)."""
    try:
        doors = EnvDoors.from_env(env)
    except ControlError as err:
        return f"the {env} stack has no settings: {err}"
    health = doors.health()
    if not health.ok:
        return f"the {env} stack is not running: {describe_health(health)}"
    stack = stacks.own_stack(env)
    try:
        _HELD[env] = StackLock(stack).acquire()
    except StackBusy as err:
        return str(err)
    stacks.check_env_code(stack, say=lambda line: print(f"warning: {line}"))
    return doors


@pytest.mark.parametrize("task_dir", task_dirs(ROOT), ids=lambda d: f"{d.parent.name}/{d.name}")
def test_every_task_is_complete(task_dir: Path) -> None:
    """Every task folder has a valid task.yaml, a verifier, gates, solutions and worlds. No stack."""
    load_task(f"{task_dir.parent.name}/{task_dir.name}", root=ROOT)
    for name in ("verifier.py", "gates.json", "solution.py", "worlds.json"):
        assert (task_dir / name).is_file(), f"{task_dir} has no {name}"


@pytest.mark.parametrize("task_dir", task_dirs(ROOT), ids=lambda d: f"{d.parent.name}/{d.name}")
def test_every_date_slot_of_the_prompt_is_resolved_by_the_verifier_and_solution(
    task_dir: Path,
) -> None:
    """A prompt's {+8d} must be the verifier's and the solution's {+8d}: the gate never reads the
    prompt, so a prompt edited alone would pass the gate and fail every model. No stack."""
    task = load_task(f"{task_dir.parent.name}/{task_dir.name}", root=ROOT)
    for name in ("verifier.py", "solution.py"):
        code = (task_dir / name).read_text(encoding="utf-8")
        for slot in slots(task.prompt):
            assert f'"{slot}"' in code, (
                f"{task.id}: the prompt has {slot}, {name} doesn't resolve it"
            )


@pytest.mark.parametrize("task_dir", task_dirs(ROOT), ids=lambda d: f"{d.parent.name}/{d.name}")
def test_worlds_json_is_fresh_and_meets_d16(task_dir: Path) -> None:
    """What `foundry gate` wrote still holds (bring it up to date: uv run foundry gate --stale)."""
    task = load_task(f"{task_dir.parent.name}/{task_dir.name}", root=ROOT)
    assert gates.stale(task, ROOT) == [], f"run: uv run foundry gate {task.id}"
    data = gates.read_worlds(task)
    worlds = data["worlds"]
    assert data["v"] == gates.GATE_VERSION and data["task"] == task.id
    assert sorted(worlds) == world_names(task.env, ROOT), "every world of the env, used or not"
    assert data["flags"] == [], "a flag blocks the task until it is resolved (owner, 2026-12-11)"
    usable = [w for w, e in worlds.items() if e["use"]]
    assert data["usable"] == len(usable) >= gates.MIN_USABLE
    for name, entry in worlds.items():
        if entry["use"]:
            assert set(entry["traps"]) <= set(data["wrongs"]), name
            assert entry.get("alreadyDone", True) is True, name  # written only when true
        else:
            assert "alreadyDone" not in entry, name
            assert entry["why"], name
            assert all(r.startswith(gates.SETUP) for r in entry["why"]), name
    assert data["traps"] == {
        t: sum(t in worlds[w]["traps"] for w in usable) for t in data["wrongs"]
    }
    assert data["alreadyDone"] == sum(bool(worlds[w].get("alreadyDone")) for w in usable)
    assert data["wrongs"] == sorted(gates.load_solution(task).wrongs)


@pytest.mark.parametrize("task, case", cases())
def test_gate(task: str, case: HandCase) -> None:
    doors = own_doors(task.split("/")[0])
    if isinstance(doors, str):
        pytest.skip(doors)
    found = run_case(doors, task, case)
    assert found.problem is None, found.problem
    if found.warning:
        warnings.warn(f"{task} {case.id}: {found.warning}", stacklevel=1)
