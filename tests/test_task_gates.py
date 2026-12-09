"""Every task's gates, from its tasks/<env>/<id>/gates.json. A task is accepted only if:

  - its folder is complete: a valid task.yaml (src/foundry/task.py), verifier.py and gates.json,
  - the untouched start state FAILS,
  - every "correct" case PASSES (and shows its expect_warning, if given),
  - every "near_misses" case FAILS (with its expect_reason, if given).

Each case: /reset, apply its steps through the env's backend API, /verify.
Needs the env's stack running (`docker compose up -d` in envs/<env>); skipped otherwise.
Ports and token come from envs/<env>/.env, over .env.example: <ENV>_API_PORT,
<ENV>_CONTROL_PORT, SIMS_CONTROL_TOKEN.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import pytest
from dotenv import dotenv_values

from foundry.task import load_task, task_dirs

ROOT = Path(__file__).resolve().parents[1]
GATE_FILES = sorted(ROOT.glob("tasks/*/*/gates.json"))


def cases() -> list[Any]:
    out = []
    for path in GATE_FILES:
        task = f"{path.parent.parent.name}/{path.parent.name}"
        gates = json.loads(path.read_text())
        out.append(pytest.param(task, "start", {"steps": []}, id=f"{task}:start"))
        for case in gates.get("correct", []):
            out.append(pytest.param(task, "correct", case, id=f"{task}:correct:{case['name']}"))
        for case in gates.get("near_misses", []):
            out.append(pytest.param(task, "near_miss", case, id=f"{task}:miss:{case['name']}"))
    return out


@cache
def env_clients(env: str) -> tuple[httpx.Client, httpx.Client]:
    env_dir = ROOT / "envs" / env
    config = {**dotenv_values(env_dir / ".env.example"), **dotenv_values(env_dir / ".env")}
    prefix = env.upper()
    control = httpx.Client(
        base_url=f"http://localhost:{config[f'{prefix}_CONTROL_PORT']}",
        headers={"Authorization": f"Bearer {config['SIMS_CONTROL_TOKEN']}"},
        timeout=10,
    )
    api = httpx.Client(base_url=f"http://localhost:{config[f'{prefix}_API_PORT']}", timeout=10)
    return control, api


@pytest.mark.parametrize("task_dir", task_dirs(ROOT), ids=lambda d: f"{d.parent.name}/{d.name}")
def test_every_task_is_complete(task_dir: Path) -> None:
    """Every task folder has a valid task.yaml, a verifier and gates. Needs no running stack."""
    load_task(f"{task_dir.parent.name}/{task_dir.name}", root=ROOT)
    for name in ("verifier.py", "gates.json"):
        assert (task_dir / name).is_file(), f"{task_dir} has no {name}"


@pytest.mark.parametrize("task, kind, case", cases())
def test_gate(task: str, kind: str, case: dict[str, Any]) -> None:
    control, api = env_clients(task.split("/")[0])
    try:
        control.get("/health").raise_for_status()
    except httpx.HTTPError:
        pytest.skip(f"the {task.split('/')[0]} stack is not running")

    control.post("/reset").raise_for_status()
    for method, path, *body in case["steps"]:
        r = api.request(method, path, json=body[0] if body else None)
        assert r.is_success, f"step {method} {path} failed: {r.status_code} {r.text}"
    r = control.post("/verify", json={"task": task})
    r.raise_for_status()
    verdict = r.json()

    if kind == "correct":
        assert verdict["passed"], verdict["reasons"]
        if "expect_warning" in case:
            assert any(case["expect_warning"] in w for w in verdict["warnings"]), verdict
    else:
        assert not verdict["passed"], f"{kind} passed: {case.get('why', case['steps'])}"
        assert verdict["reasons"]
        if "expect_reason" in case:
            assert any(case["expect_reason"] in r for r in verdict["reasons"]), verdict["reasons"]
