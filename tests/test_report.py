"""Reading a batch (phase 3.3): the report, the attempt list and the sample, over recorded attempts.

Each test builds a batch on disk under tmp_path: batches/<id>/batch.json and the runs/<id>/
attempt.json of its entries, made from the recorded attempts in tests/fixtures/events/.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from foundry import batch, report
from foundry.batch import PlanModel, PlanTask, Record
from foundry.cli import main
from foundry.task import ROOT

EVENTS = ROOT / "tests" / "fixtures" / "events"
RECORDED = {
    "PASS": json.loads((EVENTS / "todo-001-glm-5.3-flash" / "attempt.json").read_text()),
    "FAIL": json.loads((EVENTS / "todo-001-local-qwen-fail" / "attempt.json").read_text()),
    "INFRA": json.loads((EVENTS / "todo-001-timeout-infra" / "attempt.json").read_text()),
}
H1, H2 = "sha256:" + "1" * 64, "sha256:" + "2" * 64
TODO = PlanTask("todo/001", "todo", H1)
TODO2 = PlanTask("todo/002", "todo", H1)
TODO3 = PlanTask("todo/003", "todo", H1)
GLM = PlanModel("glm-5.3", local=False)
FLASH = PlanModel("glm-5.3-flash", local=False)
SIMS = {"commit": "a" * 40, "dirty": False}
HARNESS = {"commit": "b" * 40, "dirty": False, "pinned": "b" * 40}


def summary(
    label: str,
    *,
    task_hash: str = H1,
    seconds: float = 10.0,
    tokens: tuple[int, int] | None = (1000, 200),
    tool_calls: int = 4,
    reasons: list[str] | None = None,
    sims: dict[str, Any] = SIMS,
) -> dict[str, Any]:
    """A recorded attempt.json of that label, with the fields the report reads set."""
    s = copy.deepcopy(RECORDED[label])
    s.update(
        taskHash=task_hash,
        durationMs=int(seconds * 1000),
        toolCalls=tool_calls,
        sims=sims,
        harness=HARNESS,
        modelUsage=None
        if tokens is None
        else {"requests": 3, "usage": {"prompt": tokens[0], "completion": tokens[1]}},
    )
    if reasons is not None:
        if label == "FAIL":
            s["verdict"] = {"passed": False, "reasons": reasons}
        else:
            s["reasons"] = reasons
    return s


def make_batch(
    home: Path,
    tasks: list[PlanTask],
    models: list[PlanModel],
    k: int,
    results: dict[int, dict[str, Any] | None],
    **data: Any,
) -> Record:
    """Entries n in `results` are done: with that attempt.json, or lost (None); others pending."""
    entries = batch.plan_entries(tasks, models, k)
    for e in entries:
        if e["n"] not in results:
            continue
        found = results[e["n"]]
        attempt = f"2026-12-11T10-00-{e['n']:02d}Z_{e['task'].replace('/', '-')}_aaaaaa"
        e.update(state="done", attemptId=attempt, stack="todo-s1")
        (home / "runs" / attempt).mkdir(parents=True)
        if found is None:
            e.update(label=None, error="lost: the attempt wrote no attempt.json (exit -9)")
        else:
            e["label"] = found["label"]
            (home / "runs" / attempt / "attempt.json").write_text(json.dumps(found))
    return Record.create(
        home,
        {
            "v": 1,
            "id": batch.new_batch_id(),
            "command": "foundry batch run --tasks todo/001 ...",
            "createdAt": "2026-12-11T10:00:00.000Z",
            "endedAt": "2026-12-11T10:01:05.000Z",
            "tasks": [{"id": t.id, "env": t.env, "hash": t.hash} for t in tasks],
            "models": [{"name": m.name, "local": m.local} for m in models],
            "k": k,
            "sims": SIMS,
            "harness": HARNESS,
            "stopped": None,
            "resumedAt": [],
            "attempts": entries,
            **data,
        },
    )


def built(home: Path, record: Record) -> dict[str, Any]:
    return report.build(record, report.attempts(record, home / "runs"))


def row(rep: dict[str, Any], task: str, model: str) -> dict[str, Any]:
    (found,) = [r for r in rep["rows"] if (r["task"], r["model"]) == (task, model)]
    return found


# --- the report -----------------------------------------------------------------------------------


def test_counts_and_the_rate_leave_infra_out(tmp_path: Path) -> None:
    # entries alternate glm-5.3, flash: odd n are glm-5.3
    results = {
        1: summary("PASS"),
        2: summary("PASS"),
        3: summary("PASS"),
        4: summary("FAIL"),
        6: summary("INFRA"),
        8: summary("PASS"),
    }
    record = make_batch(tmp_path, [TODO], [GLM, FLASH], 4, results)
    rep = built(tmp_path, record)
    glm, flash = row(rep, "todo/001", "glm-5.3"), row(rep, "todo/001", "glm-5.3-flash")
    assert (glm["pass"], glm["fail"], glm["infra"], glm["rate"]) == (2, 0, 0, "2/2")
    assert (flash["pass"], flash["fail"], flash["infra"], flash["rate"]) == (2, 1, 1, "2/3")
    assert [r["model"] for r in rep["rows"]] == ["glm-5.3", "glm-5.3-flash"], "plan order"
    assert [(m["model"], m["rate"]) for m in rep["models"]] == [
        ("glm-5.3", "2/2"),
        ("glm-5.3-flash", "2/3"),
    ]
    totals = rep["totals"]
    assert (totals["attempts"], totals["pass"], totals["fail"], totals["infra"]) == (6, 4, 1, 1)
    assert totals["notRunYet"] == 2
    text = report.render(rep)
    assert "2/3" in text and f"2 not run yet: uv run foundry batch resume {record.id}" in text


def test_medians_are_over_results_only_and_skip_missing_usage(tmp_path: Path) -> None:
    results = {
        1: summary("PASS", seconds=10, tokens=(1000, 0), tool_calls=2),
        2: summary("PASS", seconds=20, tokens=(3000, 0), tool_calls=4),
        3: summary("FAIL", seconds=30, tokens=None, tool_calls=6),
        4: summary("INFRA", seconds=500, tokens=(90000, 0), tool_calls=40),
    }
    record = make_batch(tmp_path, [TODO], [FLASH], 4, results)
    r = row(built(tmp_path, record), "todo/001", "glm-5.3-flash")
    assert r["medianSeconds"] == 20
    assert r["medianTokens"] == 2000, "the FAIL has no usage; the INFRA is left out"
    assert r["medianToolCalls"] == 4
    # the batch's total tokens count every attempt, INFRA included: they were paid for
    assert built(tmp_path, record)["totals"]["tokens"] == 94000


def test_reasons_are_grouped_with_counts_under_their_row(tmp_path: Path) -> None:
    same = "missing: tasks 5 ('Pay electricity bill'): done should be true, is false"
    results = {
        1: summary("FAIL", reasons=[same, "unexpected: tasks 8 was deleted"]),
        2: summary("FAIL", reasons=[same]),
        3: summary("INFRA", reasons=["runner timed out after 3 s and was stopped"]),
        4: None,
    }
    record = make_batch(tmp_path, [TODO], [FLASH], 4, results)
    rep = built(tmp_path, record)
    r = row(rep, "todo/001", "glm-5.3-flash")
    assert r["failReasons"] == [
        {"reason": same, "count": 2},
        {"reason": "unexpected: tasks 8 was deleted", "count": 1},
    ]
    assert r["infraReasons"] == [
        {"reason": "runner timed out after 3 s and was stopped", "count": 1},
        {"reason": "lost: the attempt wrote no attempt.json (exit -9)", "count": 1},
    ]
    assert (r["infra"], rep["totals"]["lost"]) == (2, 1), "a lost entry counts as INFRA"
    text = report.render(rep, width=200)
    assert f"FAIL ×2   {same}" in text
    assert "INFRA ×1  lost: the attempt wrote no attempt.json" in text
    assert "(1 lost)" in text


def test_a_retried_attempt_and_its_retry_each_count(tmp_path: Path) -> None:
    record = make_batch(tmp_path, [TODO], [FLASH], 1, {1: summary("INFRA")})
    first = record.entries[0]
    first["retried"] = True
    retry = batch.new_entry(2, first, first, 1, slot=1, retry_of=1, because="INFRA")
    retry.update(state="done", attemptId="2026-12-11T10-01-00Z_todo-001_bbbbbb", label="PASS")
    (tmp_path / "runs" / retry["attemptId"]).mkdir(parents=True)
    (tmp_path / "runs" / retry["attemptId"] / "attempt.json").write_text(
        json.dumps(summary("PASS"))
    )
    record.entries.append(retry)
    rep = built(tmp_path, record)
    r = row(rep, "todo/001", "glm-5.3-flash")
    assert (r["pass"], r["infra"], r["rate"]) == (1, 1, "1/1")
    assert rep["totals"]["retried"] == 1
    listed = report.render_list(report.attempts(record, tmp_path / "runs"))
    assert "(retried)" in listed and "(retry of #1)" in listed


def test_each_attempt_shows_its_world(tmp_path: Path) -> None:
    ran = summary("PASS") | {"world": "w012"}
    before = {k: v for k, v in summary("FAIL").items() if k != "world"}  # from before 3.4c
    record = make_batch(tmp_path, [TODO], [FLASH], 4, {1: ran, 2: before, 3: None, 4: None})
    record.entries[2]["world"] = "w004"  # lost, but its entry was given a world
    shown = {a.n: a.world for a in report.attempts(record, tmp_path / "runs")}
    assert shown == {1: "w012", 2: "-", 3: "w004", 4: "-"}
    listed = report.render_list(report.attempts(record, tmp_path / "runs")).splitlines()
    assert "glm-5.3-flash  w012  PASS" in listed[0]
    assert "glm-5.3-flash  -     FAIL" in listed[1]


def test_a_batch_with_nothing_done_yet(tmp_path: Path) -> None:
    record = make_batch(tmp_path, [TODO], [FLASH], 2, {}, endedAt=None)
    rep = built(tmp_path, record)
    assert rep["rows"] == [] and rep["totals"]["notRunYet"] == 2
    text = report.render(rep)
    assert "no attempt has finished yet" in text and "not ended" in text


def test_a_task_edited_during_the_batch_gets_a_row_per_version(tmp_path: Path) -> None:
    results = {
        1: summary("PASS", task_hash=H1),
        2: summary("FAIL", task_hash=H1),
        3: summary("PASS", task_hash=H2),
    }
    record = make_batch(tmp_path, [TODO], [FLASH], 3, results)
    rep = built(tmp_path, record)
    assert [(r["taskHash"], r["rate"], r["split"]) for r in rep["rows"]] == [
        (H1, "1/2", True),
        (H2, "1/1", True),
    ]
    assert rep["warnings"][0] == (
        "todo/001 was edited during the batch: it ran as 111111111111 (at the start) ×2, "
        "222222222222 ×1; rows are per version"
    )
    text = report.render(rep)
    assert "todo/001 @111111111111" in text and "todo/001 @222222222222" in text


def test_one_version_other_than_the_batch_started_with_is_warned_about(tmp_path: Path) -> None:
    record = make_batch(tmp_path, [TODO], [FLASH], 1, {1: summary("PASS", task_hash=H2)})
    rep = built(tmp_path, record)
    assert rep["rows"][0]["split"] is False, "one version: one row"
    assert rep["warnings"] == [
        "todo/001 was edited during the batch: it ran as 222222222222 ×1; rows are per version"
    ]


def test_code_warnings_for_the_batch_and_for_attempts_on_other_code(tmp_path: Path) -> None:
    other = {"commit": "c" * 40, "dirty": True}
    record = make_batch(
        tmp_path,
        [TODO],
        [FLASH],
        2,
        {1: summary("PASS"), 2: summary("PASS", sims=other)},
        sims={"commit": "a" * 40, "dirty": True},
    )
    warnings = built(tmp_path, record)["warnings"]
    assert "SIMS has local changes: the code that ran cannot be found in a commit" in warnings
    assert any(w.startswith("2 attempts ran on other code") for w in warnings), warnings


def test_the_report_as_json(tmp_path: Path) -> None:
    record = make_batch(tmp_path, [TODO], [FLASH], 1, {1: summary("PASS")})
    data = json.loads(report.report_json(built(tmp_path, record)))
    assert set(data) == {"batch", "rows", "models", "totals", "warnings"}
    assert data["batch"]["id"] == record.id
    assert data["rows"][0]["attempts"] == [record.entries[0]["attemptId"]]


def test_tokens_read_short() -> None:
    assert [report.k_tokens(n) for n in (None, 950, 7300, 65480, 1_500_000)] == [
        "-",
        "950",
        "7.3K",
        "65.5K",
        "1.5M",
    ]


# --- the list -------------------------------------------------------------------------------------


def test_the_list_filters_combine(tmp_path: Path) -> None:
    results = {1: summary("PASS"), 2: summary("FAIL"), 3: summary("FAIL"), 4: None}
    record = make_batch(tmp_path, [TODO, TODO2], [FLASH], 2, results)
    done = report.attempts(record, tmp_path / "runs")
    assert [a.n for a in report.select(done, label="fail")] == [2, 3]
    assert [a.n for a in report.select(done, label="FAIL", task="todo/002")] == [2]
    assert [a.n for a in report.select(done, task="todo/*", model="glm-5.3")] == []
    lost = report.select(done, label="INFRA")
    assert [a.shown_label for a in lost] == ["LOST"], "INFRA includes lost attempts"
    assert report.render_list([]) == "no attempts match\n"


# --- the sample -----------------------------------------------------------------------------------


def a_big_batch(home: Path) -> Record:
    """3 tasks × 2 models × 5: 8 FAIL (never todo/003), 4 INFRA, the rest PASS."""
    results: dict[int, dict[str, Any] | None] = {}
    for e in batch.plan_entries([TODO, TODO2, TODO3], [GLM, FLASH], 5):
        n = e["n"]
        if n % 7 == 0:
            results[n] = summary("INFRA")
        elif n % 3 == 1 and e["task"] != "todo/003":
            results[n] = summary("FAIL")
        else:
            results[n] = summary("PASS")
    return make_batch(home, [TODO, TODO2, TODO3], [GLM, FLASH], 5, results)


def test_the_sample_mixes_fails_covers_every_task_and_never_takes_infra(tmp_path: Path) -> None:
    record = a_big_batch(tmp_path)
    done = report.attempts(record, tmp_path / "runs")
    sample = report.pick(done, 10, fail=3, seed=7)
    labels = [a.label for a in sample.picks]
    assert (len(labels), labels.count("FAIL"), labels.count("PASS")) == (10, 3, 7)
    assert {a.task for a in sample.picks} == {"todo/001", "todo/002", "todo/003"}
    assert len({a.n for a in sample.picks}) == 10, "no attempt twice"
    assert sample.notes == []
    # the same seed picks the same attempts
    assert [a.n for a in report.pick(done, 10, fail=3, seed=7).picks] == [a.n for a in sample.picks]


def test_the_default_mix_is_thirty_percent_fail(tmp_path: Path) -> None:
    done = report.attempts(a_big_batch(tmp_path), tmp_path / "runs")
    sample = report.pick(done, 20, seed=1)
    assert sample.fail == 6
    assert [a.label for a in sample.picks].count("FAIL") == 6


def test_the_sample_says_what_it_could_not_pick(tmp_path: Path) -> None:
    record = make_batch(tmp_path, [TODO], [FLASH], 3, {n: summary("PASS") for n in (1, 2, 3)})
    done = report.attempts(record, tmp_path / "runs")
    sample = report.pick(done, 5, fail=2, seed=1)
    assert len(sample.picks) == 3
    assert sample.notes == [
        "no FAIL attempt to pick, asked for 2",
        "only 3 PASS or FAIL attempts in the batch, asked for 5",
    ]


def test_more_tasks_than_picks_is_said(tmp_path: Path) -> None:
    done = report.attempts(a_big_batch(tmp_path), tmp_path / "runs")
    sample = report.pick(done, 2, fail=0, seed=3)
    assert len(sample.picks) == 2
    assert sample.notes == ["3 tasks but n is 2: not covered: todo/003"]


def test_review_md_is_written_once_and_holds_the_table(tmp_path: Path) -> None:
    record = a_big_batch(tmp_path)
    path, sample = report.write_sample(record.id, 6, fail=2, seed=5, home=tmp_path)
    text = path.read_text()
    assert path == record.folder / "review.md"
    assert "--seed 5" in text and "## Checklist" in text
    for a in sample.picks:
        assert f"`{a.id}`" in text
    assert (
        "| # | attempt | task | model | world | label | your verdict | your note | Claude's note |"
        in text
    )
    assert sum(1 for line in text.splitlines() if line.startswith("| ") and "`" in line) == 6
    # it may hold the owner's verdicts now: never written over without --force
    path.write_text(text + "my verdicts\n")
    with pytest.raises(report.ReportError, match="exists and may hold your verdicts"):
        report.write_sample(record.id, 6, fail=2, seed=5, home=tmp_path)
    assert path.read_text().endswith("my verdicts\n")
    again, _ = report.write_sample(record.id, 6, fail=2, seed=5, home=tmp_path, force=True)
    assert again.read_text() == text, "the same seed writes the same review"


def test_the_sample_bad_numbers_are_refused(tmp_path: Path) -> None:
    with pytest.raises(report.ReportError, match="-n must be 1 or more"):
        report.pick([], 0)
    with pytest.raises(report.ReportError, match="--fail must be between 0 and n"):
        report.pick([], 3, fail=4)


# --- the command ----------------------------------------------------------------------------------


def test_report_command_refuses_list_filters_without_list(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["report", "latest", "--label", "PASS"]) == 1
    assert "go with --list" in capsys.readouterr().err


def test_report_and_sample_on_an_unknown_batch(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["report", "2000-01-01T00-00-00Z_000000"]) == 1
    assert main(["sample", "2000-01-01T00-00-00Z_000000"]) == 1
    err = capsys.readouterr().err
    assert "foundry report: no batch" in err and "foundry sample: no batch" in err
