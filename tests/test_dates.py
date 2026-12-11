"""Date slots in prompts (src/sims/verify/dates.py): what each slot names, and how it reads."""

from __future__ import annotations

from datetime import date

import pytest

from sims.verify.dates import fill, render, resolve, slots

THU = date(2026, 12, 3)  # w000's today, a Thursday


@pytest.mark.parametrize(
    "slot, today, day",
    [
        ("{+8d}", THU, date(2026, 12, 11)),
        ("{+1d}", THU, date(2026, 12, 4)),
        ("{+30d}", THU, date(2027, 1, 2)),  # across the year
        ("{+3d}", date(2028, 2, 27), date(2028, 3, 1)),  # across a leap day
        ("{tomorrow}", THU, date(2026, 12, 4)),
        ("{tomorrow}", date(2026, 12, 31), date(2027, 1, 1)),
        ("{next saturday}", THU, date(2026, 12, 5)),
        ("{next friday}", THU, date(2026, 12, 4)),  # the next day
        ("{next thursday}", THU, date(2026, 12, 10)),  # never today: a week on
        ("{next saturday}", date(2026, 12, 5), date(2026, 12, 12)),  # on a Saturday: +7
        ("{next saturday}", date(2026, 12, 4), date(2026, 12, 5)),  # on a Friday: +1
        ("{next monday}", date(2026, 12, 31), date(2027, 1, 4)),
    ],
)
def test_resolve(slot, today, day):
    assert resolve(slot, today) == day


@pytest.mark.parametrize(
    "slot",
    [
        "+8d",
        "{+0d}",
        "{-2d}",
        "{+1000d}",
        "{+8 d}",
        "{Next Saturday}",
        "{next sat}",
        "{today}",
        "{}",
    ],
)
def test_unknown_slots_are_refused(slot):
    with pytest.raises(ValueError):
        resolve(slot, THU)


def test_render_gives_the_year_only_when_it_is_not_todays():
    assert render(date(2026, 12, 11), THU) == "Friday 11 December"
    assert render(date(2027, 1, 8), THU) == "Friday 8 January 2027"
    assert render(date(2025, 12, 31), THU) == "Wednesday 31 December 2025"


def test_fill():
    prompt = "Add it, due {+8d}, and check it {next saturday} and {tomorrow}."
    assert fill(prompt, THU) == (
        "Add it, due Friday 11 December, and check it Saturday 5 December and Friday 4 December."
    )
    assert fill(prompt, date(2026, 12, 28)) == (
        "Add it, due Tuesday 5 January 2027, and check it Saturday 2 January 2027 and "
        "Tuesday 29 December."
    )


def test_a_prompt_without_slots_is_unchanged():
    assert slots("Mark every overdue task in my Home list as done.") == []
    assert fill("Mark every overdue task.", THU) == "Mark every overdue task."


def test_slots_lists_them_in_order_and_refuses_stray_braces():
    assert slots("{next saturday} then {+8d}") == ["{next saturday}", "{+8d}"]
    for prompt in ["due {+8d", "due +8d}", "due {{+8d}}", "a {set} of things"]:
        with pytest.raises(ValueError):
            slots(prompt)
