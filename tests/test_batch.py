"""Batches (phase 3.2): the plan, the record, and the scheduler over a fake `foundry run`.

The child is tests/fixtures/fake_run.py: it takes the stack's lock as a real run does, sleeps,
writes runs/<id>/attempt.json and exits with a scripted code. No Docker, no model.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from foundry import batch, gates, stacks
from foundry.batch import BatchError, PlanModel, PlanTask, Record, Scheduler
from foundry.cli import main
from foundry.task import ROOT, load_task

FIXTURES = ROOT / "tests" / "fixtures"
FAKE_BATCH = FIXTURES / "fake_batch.py"

_spec = importlib.util.spec_from_file_location("fake_batch", FAKE_BATCH)
assert _spec and _spec.loader
fake_batch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fake_batch)

TODO = PlanTask("todo/001", "todo", "sha256:t1")
TODO2 = PlanTask("todo/002", "todo", "sha256:t2")
CAL = PlanTask("calendar/001", "calendar", "sha256:c1")
GLM = PlanModel("glm-5.3", local=False)
FLASH = PlanModel("glm-5.3-flash", local=False)
LOCAL = PlanModel("local", local=True)

USABLE = tuple(f"w{n:03d}" for n in range(12))
WORLDS = gates.PlanWorlds(
    usable=USABLE,
    traps={w: ("any_list",) if w == "w003" else () for w in USABLE},
    hash="sha256:worlds",
    already_done=frozenset({"w005"}),
)
TODO_W = PlanTask("todo/001", "todo", "sha256:t1", WORLDS)


# --- the plan -------------------------------------------------------------------------------------


def test_the_plan_runs_every_pair_once_then_again_rep_by_rep() -> None:
    entries = batch.plan_entries([TODO, TODO2], [GLM, FLASH], 2)
    assert [(e["n"], e["rep"], e["task"], e["model"]) for e in entries] == [
        (1, 1, "todo/001", "glm-5.3"),
        (2, 1, "todo/001", "glm-5.3-flash"),
        (3, 1, "todo/002", "glm-5.3"),
        (4, 1, "todo/002", "glm-5.3-flash"),
        (5, 2, "todo/001", "glm-5.3"),
        (6, 2, "todo/001", "glm-5.3-flash"),
        (7, 2, "todo/002", "glm-5.3"),
        (8, 2, "todo/002", "glm-5.3-flash"),
    ]
    assert all(e["state"] == "pending" and e["slot"] == e["n"] for e in entries)


def test_tasks_are_matched_by_id_and_pattern_once_each_in_id_order() -> None:
    known = ["calendar/001", "todo/001", "todo/002", "todo/010"]
    assert batch.match_tasks(["todo/*"], known) == ["todo/001", "todo/002", "todo/010"]
    assert batch.match_tasks(["todo/00[1-2]", "todo/001"], known) == ["todo/001", "todo/002"]
    assert batch.match_tasks(["todo/010", "calendar/*"], known) == ["calendar/001", "todo/010"]
    with pytest.raises(BatchError, match="matches no task"):
        batch.match_tasks(["todo/*", "mail/*"], known)


def test_the_shipped_task_and_models_plan() -> None:
    plan = batch.make_plan(["todo/001"], ["glm-5.3,glm-5.3-flash", "glm-5.3"], 3)
    assert [m.name for m in plan.models] == ["glm-5.3", "glm-5.3-flash"]
    assert len(plan.entries) == 6
    with pytest.raises(BatchError, match="unknown model"):
        batch.make_plan(["todo/001"], ["nope"], 1)
    with pytest.raises(BatchError, match="-k"):
        batch.make_plan(["todo/001"], ["glm-5.3"], 0)


def test_every_model_at_one_rep_runs_on_the_same_world_and_batches_line_up() -> None:
    five = batch.plan_entries([TODO_W], [GLM, FLASH], 5)
    by_rep: dict[int, set[str]] = {}
    for e in five:
        by_rep.setdefault(e["rep"], set()).add(e["world"])
    assert all(len(worlds) == 1 for worlds in by_rep.values())
    # distinct worlds while K is at most the usable count
    picked = [by_rep[rep].pop() for rep in range(1, 6)]
    assert len(set(picked)) == 5 and set(picked) <= set(USABLE)
    # a quick batch's flash × 3 runs on glm × 5's first three worlds
    three = batch.plan_entries([TODO_W], [FLASH], 3)
    assert [e["world"] for e in three] == picked[:3]
    # the same plan again, the same worlds; another seed, another order
    assert batch.plan_entries([TODO_W], [GLM, FLASH], 5) == five
    other = [batch.pick_world(1, "todo/001", USABLE, rep) for rep in range(1, 6)]
    assert other != picked
    # each entry carries its world's traps, and whether the task is already done there
    assert all(e["traps"] == (["any_list"] if e["world"] == "w003" else []) for e in five)
    assert all(e["alreadyDone"] == (e["world"] == "w005") for e in five)


def test_reps_past_the_usable_worlds_go_round_again() -> None:
    two = ("w001", "w002")
    picks = [batch.pick_world(0, "todo/001", two, rep) for rep in range(1, 5)]
    assert sorted(picks[:2]) == list(two) and picks[2:] == picks[:2]


def test_a_task_without_worlds_runs_on_w000() -> None:
    (entry,) = batch.plan_entries([TODO], [GLM], 1)
    assert entry["world"] is None and entry["traps"] is None and entry["alreadyDone"] is None


def test_the_plan_takes_each_tasks_worlds_and_refuses_a_task_its_gate_has_not_passed() -> None:
    plan = batch.make_plan(
        ["todo/001"], ["glm-5.3"], 2, seed=7, worlds_for=lambda _task, _root: WORLDS
    )
    assert plan.seed == 7 and plan.tasks[0].worlds == WORLDS
    assert [e["world"] for e in plan.entries] == [
        batch.pick_world(7, "todo/001", USABLE, rep) for rep in (1, 2)
    ]

    def refuse(task: Any, _root: Path) -> gates.PlanWorlds:
        raise gates.GateError(f"{task.id}: worlds.json has flags for review: any_list passes")

    with pytest.raises(BatchError) as err:
        batch.make_plan(["todo/001"], ["glm-5.3"], 1, worlds_for=refuse)
    assert "todo/001: worlds.json has flags for review" in str(err.value)
    assert str(err.value).endswith("uv run foundry gate --stale")
    # a mistyped model is named first
    with pytest.raises(BatchError, match="unknown model"):
        batch.make_plan(["todo/001"], ["nope"], 1, worlds_for=refuse)


def test_the_shipped_task_plans_on_its_gated_worlds() -> None:
    plan = batch.make_plan(["todo/001"], ["glm-5.3-flash"], 8)
    worlds = [e["world"] for e in plan.entries]
    assert len(set(worlds)) == 8
    assert set(worlds) <= set(gates.plan_worlds(load_task("todo/001")).usable)
    assert plan.tasks[0].worlds == gates.plan_worlds(load_task("todo/001"))


def test_stacks_follow_attempts_at_once_never_more_than_an_envs_share() -> None:
    entries = batch.plan_entries([TODO, CAL], [GLM], 3)
    assert batch.stack_counts(entries, 4) == {"calendar": 3, "todo": 3}
    assert batch.stack_counts(entries, 2) == {"calendar": 2, "todo": 2}
    for e in entries[:4]:
        e["state"] = "done"
    assert batch.stack_counts(entries, 4) == {"calendar": 1, "todo": 1}


def test_the_batch_reference_of_a_run() -> None:
    assert batch.parse_ref("2026-12-11T10-00-00Z_1a2b3c:7") == {
        "id": "2026-12-11T10-00-00Z_1a2b3c",
        "n": 7,
    }
    for bad in ("2026-12-11T10-00-00Z_1a2b3c", "x:1", "2026-12-11T10-00-00Z_1a2b3c:0"):
        with pytest.raises(BatchError):
            batch.parse_ref(bad)


def test_a_child_gets_the_batch_image_or_runs_on_the_host(tmp_path: Path) -> None:
    record = new_record(tmp_path, batch.plan_entries([TODO], [GLM, LOCAL], 1))
    record.data["image"] = {"tag": "sims-foundry-runner:abc", "id": "sha256:1"}
    stack = stacks.pool_stack("todo", 2)
    for e in record.entries:
        e["attemptId"] = "2026-12-11T10-00-00Z_todo-001_aaaaaa"
    remote, local = (batch.child_command(record, e, stack) for e in record.entries)
    assert remote[1:4] == ["-m", "foundry", "run"]
    assert remote[remote.index("--stack") + 1] == "todo-s2"
    assert remote[remote.index("--batch") + 1] == f"{record.id}:1"
    assert remote[-2:] == ["--image", "sims-foundry-runner:abc"]
    assert local[-1] == "--host" and "--image" not in local


def test_a_child_resets_to_its_entrys_world_and_an_old_entry_to_w000(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO_W], [GLM, LOCAL], 1)
    entries += batch.plan_entries([TODO], [GLM], 1)  # a batch from before 3.4d: no world
    record = new_record(tmp_path, entries)
    record.data["image"] = {"tag": "sims-foundry-runner:abc", "id": "sha256:1"}
    stack = stacks.pool_stack("todo", 1)
    for e in record.entries:
        e["attemptId"] = "2026-12-11T10-00-00Z_todo-001_aaaaaa"
    remote, local, old = (batch.child_command(record, e, stack) for e in record.entries)
    world = entries[0]["world"]
    at = remote.index("--attempt-id")
    assert remote[at + 2 : at + 4] == ["--world", world]
    assert remote[-2:] == ["--image", "sims-foundry-runner:abc"]
    assert local[local.index("--world") + 1] == world and local[-1] == "--host"
    assert "--world" not in old


# --- the record -----------------------------------------------------------------------------------


def new_record(home: Path, entries: list[dict[str, Any]], **data: Any) -> Record:
    return Record.create(
        home,
        {
            "v": 1,
            "id": batch.new_batch_id(),
            "tasks": [],
            "envs": {},
            "parallel": 4,
            "timeoutS": 60.0,
            "image": None,
            "stopped": None,
            "resumedAt": [],
            "attempts": entries,
            **data,
        },
    )


def test_the_record_is_written_whole_and_read_back(tmp_path: Path) -> None:
    record = new_record(tmp_path, batch.plan_entries([TODO], [GLM], 2))
    record.entries[0]["state"] = "done"
    record.save()
    assert not list(record.folder.glob("*.tmp"))
    again = Record.load(record.id, tmp_path)
    assert again.entries[0]["state"] == "done"
    assert Record.load("latest", tmp_path).id == record.id
    with pytest.raises(BatchError, match="no batch"):
        Record.load("2026-01-01T00-00-00Z_000000", tmp_path)


def test_one_process_at_a_time_works_on_a_batch(tmp_path: Path) -> None:
    record = new_record(tmp_path, []).lock()
    with pytest.raises(BatchError, match="in use"):
        Record.load(record.id, tmp_path).lock()
    record.unlock()
    Record.load(record.id, tmp_path).lock().unlock()


def test_an_orphan_without_a_pid_is_gone_and_never_signalled() -> None:
    orphan = batch.Orphan(None)
    assert orphan.poll() == -1
    orphan.send_signal(signal.SIGTERM)  # would reach this process's group with pid 0
    orphan.kill()


# --- the scheduler, over the fake child ----------------------------------------------------------


def scheduler(
    home: Path,
    entries: list[dict[str, Any]],
    pools: dict[str, int],
    *,
    script: dict[str, Any] | None = None,
    said: list[str] | None = None,
    **data: Any,
) -> Scheduler:
    record = new_record(home, entries, **data)
    script_file = home / "script.json"
    script_file.write_text(json.dumps(script or {}))
    return Scheduler(
        record,
        fake_batch.pools_of([f"{env}:{n}" for env, n in pools.items()]),
        home=home,
        command=fake_batch.fake_command(home, script_file),
        say=(said.append if said is not None else lambda _line: None),
        poll_s=0.02,
    )


def spans(home: Path) -> list[dict[str, Any]]:
    path = home / "spans.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def most_at_once(found: list[dict[str, Any]]) -> int:
    edges = sorted([(s["start"], 1) for s in found] + [(s["end"], -1) for s in found])
    now = peak = 0
    for _t, step in edges:
        now += step
        peak = max(peak, now)
    return peak


def overlap(found: list[dict[str, Any]]) -> bool:
    ordered = sorted(found, key=lambda s: s["start"])
    return any(b["start"] < a["end"] for a, b in itertools.pairwise(ordered))


def test_a_batch_runs_every_entry_parallel_at_a_time_never_two_on_a_stack(
    tmp_path: Path,
) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 8)
    sched = scheduler(
        tmp_path, entries, {"todo": 4}, script={str(n): {"sleep": 0.3} for n in range(1, 9)}
    )
    assert sched.drive() == 0
    found = spans(tmp_path)
    assert len(found) == 8
    assert all(e["state"] == "done" and e["label"] == "PASS" for e in sched.record.entries)
    assert {e["stack"] for e in sched.record.entries} == {f"todo-s{i}" for i in range(1, 5)}
    for stack in {s["stack"] for s in found}:
        assert not overlap([s for s in found if s["stack"] == stack]), stack
    assert most_at_once(found) == 4
    # every entry points at its attempt's files, and its console log
    for e in sched.record.entries:
        assert (tmp_path / "runs" / e["attemptId"] / "attempt.json").is_file()
        assert sched.record.console(e["n"]).read_text().startswith("$ ")
    on_disk = json.loads(sched.record.path.read_text())
    assert on_disk["stopped"] is None and on_disk["endedAt"]


def test_parallel_counts_attempts_over_every_env(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO, CAL], [FLASH], 4)
    sched = scheduler(
        tmp_path,
        entries,
        {"todo": 3, "calendar": 3},
        script={str(n): {"sleep": 0.25} for n in range(1, 9)},
        parallel=3,
    )
    assert sched.drive() == 0
    assert most_at_once(spans(tmp_path)) == 3


def test_one_local_attempt_at_a_time(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [LOCAL, FLASH], 3)
    sched = scheduler(
        tmp_path, entries, {"todo": 4}, script={str(n): {"sleep": 0.25} for n in range(1, 7)}
    )
    assert sched.drive() == 0
    local = [s for s in spans(tmp_path) if s["local"]]
    assert len(local) == 3 and not overlap(local)


def test_an_infra_attempt_is_retried_once_and_both_are_kept(tmp_path: Path) -> None:
    said: list[str] = []
    entries = batch.plan_entries([TODO], [FLASH], 2)
    # entry 1 is INFRA, and so is its retry (entry 3): no third try
    sched = scheduler(
        tmp_path, entries, {"todo": 2}, script={"1": {"exit": 3}, "3": {"exit": 3}}, said=said
    )
    assert sched.drive() == 0
    got = {e["n"]: e for e in sched.record.entries}
    assert sorted(got) == [1, 2, 3]
    assert (got[1]["label"], got[1]["retried"]) == ("INFRA", True)
    assert (got[3]["label"], got[3]["retryOf"], got[3]["because"]) == ("INFRA", 1, "INFRA")
    assert got[3]["retried"] is False and got[3]["slot"] == 1
    assert got[2]["label"] == "PASS"
    assert any("retried as #3" in line for line in said)


def test_a_retry_runs_on_its_entrys_world(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO_W], [FLASH], 2)
    sched = scheduler(tmp_path, entries, {"todo": 2}, script={"1": {"exit": 3}})
    assert sched.drive() == 0
    got = {e["n"]: e for e in sched.record.entries}
    assert got[3]["retryOf"] == 1
    assert (got[3]["world"], got[3]["traps"]) == (got[1]["world"], got[1]["traps"])
    assert got[3]["alreadyDone"] is got[1]["alreadyDone"] is not None
    ran = json.loads((tmp_path / "runs" / got[3]["attemptId"] / "attempt.json").read_text())
    assert ran["world"] == got[1]["world"]


def test_a_fail_is_a_result_not_retried(tmp_path: Path) -> None:
    sched = scheduler(
        tmp_path, batch.plan_entries([TODO], [FLASH], 1), {"todo": 1}, script={"1": {"exit": 2}}
    )
    assert sched.drive() == 0
    assert [(e["label"], e["exitCode"]) for e in sched.record.entries] == [("FAIL", 2)]


def test_a_broken_setup_starts_no_more_attempts(tmp_path: Path) -> None:
    said: list[str] = []
    entries = batch.plan_entries([TODO], [FLASH], 4)
    sched = scheduler(
        tmp_path, entries, {"todo": 1}, script={"2": {"exit": 1}}, said=said, parallel=1
    )
    assert sched.drive() == batch.NOT_STARTED_EXIT
    states = [(e["n"], e["state"]) for e in sched.record.entries]
    assert states == [(1, "done"), (2, "pending"), (3, "pending"), (4, "pending")]
    assert "the setup is broken" in sched.record.entries[1]["error"]
    assert sched.record.data["stopped"].startswith("setup broken")
    assert any("could not start" in line for line in said)


def test_a_busy_stack_puts_the_entry_back_and_it_runs_later(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 2)
    sched = scheduler(tmp_path, entries, {"todo": 1}, script={"1": {"exit": 4, "once": True}})
    assert sched.drive() == 0
    assert [e["label"] for e in sched.record.entries] == ["PASS", "PASS"]


def test_a_stack_held_by_another_run_is_not_used(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 3)
    sched = scheduler(tmp_path, entries, {"todo": 2})
    with stacks.StackLock(stacks.pool_stack("todo", 1), tmp_path):
        assert sched.drive() == 0
    assert {e["stack"] for e in sched.record.entries} == {"todo-s2"}


def test_ctrl_c_once_lets_the_running_attempts_finish(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 6)
    sched = scheduler(
        tmp_path, entries, {"todo": 2}, script={str(n): {"sleep": 0.6} for n in range(1, 7)}
    )
    threading.Timer(0.3, sched.request_stop).start()
    assert sched.drive() == batch.STOPPED_EXIT
    states = [(e["state"], e["label"]) for e in sched.record.entries]
    assert states[:2] == [("done", "PASS"), ("done", "PASS")]
    assert all(s == ("pending", None) for s in states[2:])
    assert sched.record.data["stopped"] == "stopped by Ctrl-C"


def test_ctrl_c_twice_stops_the_running_ones_and_puts_them_back(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 4)
    sched = scheduler(
        tmp_path, entries, {"todo": 2}, script={str(n): {"sleep": 5} for n in range(1, 5)}
    )
    threading.Timer(0.4, lambda: sched.request_stop(2)).start()
    started = time.monotonic()
    assert sched.drive() == batch.STOPPED_EXIT
    assert time.monotonic() - started < 4
    got = sched.record.entries
    assert [(e["label"], e["retried"]) for e in got[:2]] == [("INFRA", True), ("INFRA", True)]
    retries = [e for e in got if e["because"] == "stopped"]
    assert [(e["retryOf"], e["state"]) for e in retries] == [(1, "pending"), (2, "pending")]
    # being stopped does not use up the D5 retry
    assert all(e["slot"] in (1, 2) for e in retries)


def test_a_hung_child_is_stopped_then_killed_and_its_entry_retried(tmp_path: Path) -> None:
    said: list[str] = []
    entries = batch.plan_entries([TODO], [FLASH], 2)
    sched = scheduler(
        tmp_path,
        entries,
        {"todo": 2},
        script={"1": {"sleep": 30, "ignore_term": True}, "2": {"sleep": 30}},
        said=said,
        timeoutS=0.2,
    )
    sched.grace_s, sched.kill_after_s = 0.2, 0.3
    assert sched.drive() == 0
    got = {e["n"]: e for e in sched.record.entries}
    # entry 1 ignored SIGTERM and was killed: no attempt.json, lost; entry 2 ended INFRA
    assert got[1]["label"] is None and got[1]["error"].startswith("stopped by the batch")
    assert got[2]["label"] == "INFRA"
    assert {(e["retryOf"], e["because"]) for e in got.values() if e["retryOf"]} == {
        (1, "lost"),
        (2, "INFRA"),
    }
    assert any("stopping it" in line for line in said)


# --- signals and a killed batch, in a process of its own -------------------------------------------


def start_fake_batch(
    home: Path, record: Record, script: dict[str, Any], *pools: str, resume: bool = False
) -> subprocess.Popen[str]:
    script_file = home / "script.json"
    script_file.write_text(json.dumps(script))
    record.save()
    return subprocess.Popen(
        [
            sys.executable,
            str(FAKE_BATCH),
            *(["resume"] if resume else []),
            str(home),
            record.id,
            str(script_file),
            *pools,
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def wait_for(check, timeout: float = 10.0) -> None:  # type: ignore[no-untyped-def]
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def running_count(home: Path, record: Record) -> int:
    data = json.loads(record.path.read_text())
    return sum(1 for e in data["attempts"] if e["state"] == "running")


def test_real_ctrl_c_twice_reaches_only_the_batch_which_stops_its_children(tmp_path: Path) -> None:
    record = new_record(tmp_path, batch.plan_entries([TODO], [FLASH], 4))
    proc = start_fake_batch(
        tmp_path, record, {str(n): {"sleep": 20} for n in range(1, 5)}, "todo:2"
    )
    wait_for(lambda: running_count(tmp_path, record) == 2)
    time.sleep(0.3)
    proc.send_signal(signal.SIGINT)
    time.sleep(0.3)
    # once: the children run on (they are in sessions of their own)
    assert running_count(tmp_path, record) == 2
    proc.send_signal(signal.SIGINT)
    out, _ = proc.communicate(timeout=15)
    assert proc.returncode == batch.STOPPED_EXIT, out
    data = json.loads(record.path.read_text())
    assert [e["label"] for e in data["attempts"][:2]] == ["INFRA", "INFRA"]
    assert sum(1 for e in data["attempts"] if e["state"] == "pending") == 4


def test_a_killed_batch_leaves_a_whole_record_and_resume_finishes_it(tmp_path: Path) -> None:
    record = new_record(tmp_path, batch.plan_entries([TODO], [FLASH], 4))
    script = {str(n): {"sleep": 3} for n in range(1, 5)}
    proc = start_fake_batch(tmp_path, record, script, "todo:2")
    wait_for(lambda: running_count(tmp_path, record) == 2)
    # both children have read their script (it marks that), so the resume's empty script below
    # can't reach them
    wait_for(lambda: all((tmp_path / f"started-{n}").exists() for n in (1, 2)))
    proc.kill()
    proc.wait()
    # the record is whole, and its two children outlive the batch
    data = json.loads(record.path.read_text())
    left_running = [e for e in data["attempts"] if e["state"] == "running"]
    assert len(left_running) == 2
    assert all(batch.still_ours(e["pid"], e["attemptId"]) for e in left_running)

    again = start_fake_batch(tmp_path, Record.load(record.id, tmp_path), {}, "todo:2", resume=True)
    out, _ = again.communicate(timeout=30)
    assert again.returncode == 0, out
    assert "still running from before" in out
    data = json.loads(record.path.read_text())
    assert [(e["n"], e["state"], e["label"]) for e in data["attempts"]] == [
        (1, "done", "PASS"),
        (2, "done", "PASS"),
        (3, "done", "PASS"),
        (4, "done", "PASS"),
    ]
    # the adopted ones were waited for, not run again: one attempt folder per entry
    assert len(list((tmp_path / "runs").iterdir())) == 4
    # it ends with the report (src/foundry/report.py)
    assert "PASS FAIL INFRA" in out and "4/4" in out, out
    assert "total: 4 attempts: 4 PASS, 0 FAIL, 0 INFRA" in out, out


def test_resume_judges_a_left_entry_by_its_files(tmp_path: Path) -> None:
    entries = batch.plan_entries([TODO], [FLASH], 3)
    gone_done, gone_lost, never = entries
    gone_done.update(
        state="running", attemptId="2026-12-11T10-00-00Z_todo-001_aaaaa1", stack="todo-s1", pid=None
    )
    gone_lost.update(
        state="running", attemptId="2026-12-11T10-00-00Z_todo-001_aaaaa2", stack="todo-s2", pid=None
    )
    never.update(
        state="running", attemptId="2026-12-11T10-00-00Z_todo-001_aaaaa3", stack="todo-s3", pid=None
    )
    (tmp_path / "runs" / gone_done["attemptId"]).mkdir(parents=True)
    (tmp_path / "runs" / gone_done["attemptId"] / "attempt.json").write_text('{"label": "FAIL"}')
    (tmp_path / "runs" / gone_lost["attemptId"]).mkdir(parents=True)
    sched = scheduler(tmp_path, entries, {"todo": 3})
    batch.adopt_left_running(sched, lambda _line: None)
    assert sched.drive() == 0
    got = {e["n"]: e for e in sched.record.entries}
    assert (got[1]["label"], got[1]["exitCode"]) == ("FAIL", None)
    assert got[2]["label"] is None and got[2]["error"].startswith("lost")
    # entry 3 never made an attempt: it ran again, and entry 2's retry ran too
    assert got[3]["label"] == "PASS"
    assert any(e["retryOf"] == 2 and e["label"] == "PASS" for e in got.values())


def test_resume_refuses_a_batch_another_process_holds(tmp_path: Path) -> None:
    record = new_record(tmp_path, batch.plan_entries([TODO], [FLASH], 1)).lock()
    try:
        with pytest.raises(BatchError, match="in use"):
            batch.resume(record.id, home=tmp_path)
    finally:
        record.unlock()


# --- the command ----------------------------------------------------------------------------------


def test_a_dry_run_shows_the_plan_and_records_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "batch",
            "run",
            "--tasks",
            "todo/001",  # one shipped task, however many others there are (patterns: match_tasks)
            "--models",
            "glm-5.3,glm-5.3-flash",
            "-k",
            "5",
            "--parallel",
            "10",
            "--dry-run",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "attempts:  10: each of the 2 task × model pairs 5 times" in out
    assert "stacks: todo ×10" in out
    assert not (ROOT / "batches" / out.split()[1]).exists()


def test_batch_run_refuses_what_it_cannot_plan(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["batch", "run", "--tasks", "mail/*", "--models", "glm-5.3", "-k", "1"]) == 1
    assert "matches no task" in capsys.readouterr().err
    assert (
        main(
            [
                "batch",
                "run",
                "--tasks",
                "todo/001",
                "--models",
                "glm-5.3",
                "-k",
                "1",
                "--parallel",
                "0",
                "--dry-run",
            ]
        )
        == 1
    )


def test_batches_are_not_tracked() -> None:
    assert "batches/" in (ROOT / ".gitignore").read_text().splitlines()


@pytest.mark.parametrize(
    ("argv", "says"),
    [
        (["--host", "--image", "x"], "not with --host"),
        (["--attempt-id", "2026-12-11T10-00-00Z_todo-002_aaaaaa"], "is not an id for todo/001"),
        (["--batch", "nope:1"], "expected <batch id>:<entry number>"),
    ],
)
def test_run_refuses_bad_batch_options(
    argv: list[str], says: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["run", "todo/001", *argv]) == 1
    assert says in capsys.readouterr().err


def test_an_attempt_id_whose_folder_exists_is_refused(tmp_path: Path) -> None:
    from foundry.attempt import RunnerError, check_attempt_id

    task = load_task("todo/001")
    good = "2026-12-11T10-00-00Z_todo-001_abcdef"
    assert check_attempt_id(good, task, tmp_path) == good
    (tmp_path / good).mkdir()
    with pytest.raises(RunnerError, match="exists already"):
        check_attempt_id(good, task, tmp_path)


# --- worlds in the record and on resume -----------------------------------------------------------


def test_the_record_keeps_the_world_seed_and_each_tasks_worlds_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = batch.Plan([TODO_W], [FLASH], 2, batch.plan_entries([TODO_W], [FLASH], 2, 5), 5)
    monkeypatch.setattr(batch, "make_plan", lambda *_a, **_k: plan)
    monkeypatch.setattr(batch, "env_hash", lambda _env, _home: "sha256:env")
    driven: list[Record] = []
    monkeypatch.setattr(batch, "_drive", lambda record, _home, _say: driven.append(record) or 0)
    said: list[str] = []
    assert (
        batch.run(["todo/001"], ["glm-5.3-flash"], 2, yes=True, home=tmp_path, say=said.append) == 0
    )
    assert any(
        line.startswith("  worlds:    seed 5; usable per task: todo/001 12") for line in said
    )
    data = json.loads(driven[0].path.read_text())
    assert data["worldSeed"] == 5
    assert data["tasks"] == [
        {"id": "todo/001", "env": "todo", "hash": "sha256:t1", "worlds": "sha256:worlds"}
    ]
    assert [e["world"] for e in data["attempts"]] == [
        batch.pick_world(5, "todo/001", USABLE, rep) for rep in (1, 2)
    ]


@pytest.mark.parametrize(
    ("stale", "now", "says"),
    [
        (["solution.py changed"], "sha256:old", "worlds.json is out of date: solution.py changed"),
        ([], "sha256:new", "worlds.json changed since the batch started"),
    ],
)
def test_resume_says_when_a_tasks_worlds_moved_and_asks(
    stale: list[str],
    now: str,
    says: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    task = load_task("todo/001")
    monkeypatch.setattr(batch, "load_task", lambda _id, _home: task)
    monkeypatch.setattr(gates, "stale", lambda _task, _root: stale)
    monkeypatch.setattr(gates, "worlds_hash", lambda _task: now)
    record = new_record(
        tmp_path,
        batch.plan_entries([TODO_W], [FLASH], 1),
        tasks=[{"id": "todo/001", "env": "todo", "hash": task.hash, "worlds": "sha256:old"}],
    )
    said: list[str] = []
    code = batch.resume(record.id, home=tmp_path, say=said.append, ask=lambda _q: "n")
    assert code == batch.NOT_STARTED_EXIT
    assert f"  ! task todo/001's {says}" in said
    assert said[-1] == "not resumed"
