"""One label per attempt: PASS, FAIL or INFRA, decided by Foundry control.

INFRA means our env or runner failed, so the attempt says nothing about the model: keep it on disk,
never use it as data. Any reason at all makes an attempt INFRA; only a clean attempt takes the
verifier's verdict.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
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
) -> Labelled:
    """
    pre_health / post_health: the env before the reset and after the runner (None: not reached)
    errors: control's own failed stages (reset, date, the runner not starting or not reporting, verify)
    runner_reasons: the runner's report: its failed stages, the bridge's and the model's infra reasons
    today: the world date the run was stamped with; the verifier must have used the same
    """
    reasons: list[str] = []
    if not pre_health.ok:
        reasons.append(f"env unhealthy before start: {describe_health(pre_health)}")

    reasons.extend(errors)
    reasons.extend(runner_reasons)
    if post_health is not None and not post_health.ok:
        reasons.append(f"env unhealthy after the run: {describe_health(post_health)}")

    # two dates in one attempt make its verdict meaningless (notes04 §7)
    details = verdict.get("details") if verdict else None
    judged = details.get("today") if isinstance(details, dict) else None
    if today and isinstance(judged, str) and judged != today:
        reasons.append(f"clock: run stamped {today}, verifier used {judged}")

    if verdict is None and not reasons:
        reasons.append("no verdict")

    if reasons:
        return Labelled("INFRA", reasons)
    return Labelled("PASS" if verdict and verdict["passed"] else "FAIL", [])
