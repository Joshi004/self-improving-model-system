"""Foundry control's label (src/foundry/label.py): the rules foundry/runner/infra.ts had, case for case."""

from __future__ import annotations

from foundry.control import Health
from foundry.label import EXIT_CODE, Labelled, label

HEALTHY = Health(ok=True, services={"db": "ok", "backend": "ok", "mcp": "ok"})
BACKEND_DOWN = Health(
    ok=False,
    services={"db": "ok", "backend": "down: ConnectError", "mcp": "ok"},
    error="HTTP 503",
)
UNREACHABLE = Health(ok=False, services=None, error="ConnectError: [Errno 61] Connection refused")
FLAGGED = [
    "todo__complete_task (c1): env backend_unreachable: POST /tasks/5/complete: ConnectError"
]


def verdict(passed: bool, **details: str) -> dict:
    return {"task": "todo/001", "passed": passed, "reasons": [], "warnings": [], "details": details}


def test_a_clean_attempt_takes_the_verdict() -> None:
    base = {"pre_health": HEALTHY, "post_health": HEALTHY}
    assert label(**base, verdict=verdict(True)) == Labelled("PASS", [])
    assert label(**base, verdict=verdict(False)) == Labelled("FAIL", [])


def test_an_env_down_before_the_start_is_infra_and_says_what_was_down() -> None:
    assert label(pre_health=BACKEND_DOWN) == Labelled(
        "INFRA", ["env unhealthy before start: backend down: ConnectError"]
    )
    assert "Connection refused" in label(pre_health=UNREACHABLE).reasons[0]


def test_a_runner_infra_reason_outweighs_a_pass_verdict() -> None:
    result = label(
        pre_health=HEALTHY, post_health=HEALTHY, runner_reasons=FLAGGED, verdict=verdict(True)
    )
    assert result == Labelled("INFRA", FLAGGED)


def test_an_env_down_after_the_run_is_infra() -> None:
    result = label(pre_health=HEALTHY, post_health=BACKEND_DOWN, verdict=verdict(False))
    assert result == Labelled("INFRA", ["env unhealthy after the run: backend down: ConnectError"])


def test_a_failed_control_call_or_setup_is_infra() -> None:
    result = label(pre_health=HEALTHY, errors=["verify failed: /verify: HTTP 500 boom"])
    assert result == Labelled("INFRA", ["verify failed: /verify: HTTP 500 boom"])


def test_no_verdict_and_no_other_reason_is_still_infra() -> None:
    assert label(pre_health=HEALTHY, post_health=HEALTHY) == Labelled("INFRA", ["no verdict"])


def test_the_run_is_judged_on_the_date_it_was_stamped_with_or_it_is_infra() -> None:
    base = {"pre_health": HEALTHY, "post_health": HEALTHY}
    judged = verdict(True, today="2026-12-03")
    assert label(**base, verdict=judged, today="2026-12-03") == Labelled("PASS", [])
    assert label(**base, verdict=judged, today="2026-12-05") == Labelled(
        "INFRA", ["clock: run stamped 2026-12-05, verifier used 2026-12-03"]
    )
    # no date in the verdict: no check
    assert label(**base, verdict=verdict(False), today="2026-12-03").label == "FAIL"


def test_since_3_4b_the_time_of_day_is_checked_too() -> None:
    base = {"pre_health": HEALTHY, "post_health": HEALTHY, "today": "2027-03-15"}
    judged = verdict(True, today="2027-03-15", clock="2027-03-15T18:30:00")
    assert label(**base, verdict=judged, now="2027-03-15T18:30:00") == Labelled("PASS", [])
    # one time written two ways is one time
    assert label(**base, verdict=judged, now="2027-03-15T18:30").label == "PASS"
    assert label(**base, verdict=judged, now="2027-03-15T10:00:00") == Labelled(
        "INFRA", ["clock: run stamped 2027-03-15T10:00:00, verifier used 2027-03-15T18:30:00"]
    )
    # a verdict from before 3.4b has no clock: its date is still checked
    assert label(**base, verdict=verdict(True, today="2027-03-14"), now="2027-03-15T18:30:00") == (
        Labelled("INFRA", ["clock: run stamped 2027-03-15, verifier used 2027-03-14"])
    )


def test_exit_codes() -> None:
    assert EXIT_CODE == {"PASS": 0, "FAIL": 2, "INFRA": 3}
