"""One label per attempt: PASS, FAIL or INFRA, decided by Foundry control.

INFRA means our env or runner failed, so the attempt says nothing about the model: keep it on disk,
never use it as data. Any reason at all makes an attempt INFRA; only a clean attempt takes the
verifier's verdict.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from foundry.control import Health, describe_health

Label = Literal["PASS", "FAIL", "INFRA"]

EXIT_CODE: dict[Label, int] = {"PASS": 0, "FAIL": 2, "INFRA": 3}


@dataclass(frozen=True)
class Labelled:
    label: Label
    reasons: list[str]


def label(
    *,
    pre_health: Health,
    post_health: Health | None = None,
    errors: Sequence[str] = (),
    runner_reasons: Sequence[str] = (),
    verdict: dict[str, Any] | None = None,
    today: str | None = None,
    now: str | None = None,
) -> Labelled:
    """
    pre_health / post_health: the env before the reset and after the runner (None: not reached)
    errors: control's own failed stages (reset, the world's clock, the runner not starting or not
        reporting, verify)
    runner_reasons: the runner's report: its failed stages, the bridge's and the model's infra reasons
    today, now: the world's date, and its date and time, that the run was stamped with; the
        verifier must have used the same (`details.today` and, since 3.4b, `details.clock`)
    """
    reasons: list[str] = []
    if not pre_health.ok:
        reasons.append(f"env unhealthy before start: {describe_health(pre_health)}")

    reasons.extend(errors)
    reasons.extend(runner_reasons)
    if post_health is not None and not post_health.ok:
        reasons.append(f"env unhealthy after the run: {describe_health(post_health)}")

    # two clocks in one attempt make its verdict meaningless (notes04 §7)
    mismatch = clock_mismatch(verdict, today=today, now=now)
    if mismatch:
        reasons.append(mismatch)

    if verdict is None and not reasons:
        reasons.append("no verdict")

    if reasons:
        return Labelled("INFRA", reasons)
    return Labelled("PASS" if verdict and verdict["passed"] else "FAIL", [])


def clock_mismatch(
    verdict: dict[str, Any] | None, *, today: str | None = None, now: str | None = None
) -> str | None:
    """Why the verdict was judged on another clock than the one the run had, or None when it wasn't.

    Compares `now` (the date and time) with the verdict's `details.clock`; a verdict from before 3.4b has
    no clock, so then `today` is compared with `details.today`. Used by attempts (label above) and by the
    gate (src/foundry/gates.py), whose solutions run on the clock of the world they reset to.
    """
    details = verdict.get("details") if verdict else None
    details = details if isinstance(details, dict) else {}
    judged_now, judged_today = details.get("clock"), details.get("today")
    if now and isinstance(judged_now, str):
        if _instant(judged_now) != _instant(now):
            return f"clock: run stamped {now}, verifier used {judged_now}"
    elif today and isinstance(judged_today, str) and judged_today != today:
        return f"clock: run stamped {today}, verifier used {judged_today}"
    return None


def _instant(text: str) -> datetime | str:
    """A date and time, compared as values (10:00 and 10:00:00 are one time); the text if it isn't one."""
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return text
