"""Date slots in task prompts: {+8d}, {tomorrow}, {next saturday}.

A prompt names dates relative to the world's today, so it means the same on every world:

    prompt: Add "Call the plumber" to my Home list, due {+8d}, ...

After reset, Foundry fills the slots from the world's today (src/foundry/attempt.py), and the model
reads "due Friday 11 December". The verifier and the solutions resolve the same slot with this same
code, so they agree with the prompt the model saw:

    due = resolve("{+8d}", world.today)

The slots:
  {+Nd}             N days after today, 1 to 999
  {tomorrow}        the day after today
  {next <weekday>}  the first such weekday strictly after today: on a Thursday, {next saturday}
                    is in 2 days; on a Saturday, in 7

A filled date reads "Friday 11 December", and "Friday 8 January 2027" when its year isn't today's.
A prompt holds no other braces.

Standard library only: the control containers mount this folder at /srv/sims/verify.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)

_SLOT = re.compile(r"\{([^{}]*)\}")
_DAYS = re.compile(r"\+([1-9][0-9]{0,2})d")
_NEXT = re.compile(r"next (" + "|".join(WEEKDAYS) + r")")


def slots(prompt: str) -> list[str]:
    """The slots in a prompt, in order, as written ("{+8d}").

    Raises ValueError for a slot it doesn't know, or a brace outside a slot.
    """
    found = [m.group(0) for m in _SLOT.finditer(prompt)]
    for slot in found:
        resolve(slot, date(2000, 1, 1))  # raises for an unknown one
    rest = _SLOT.sub("", prompt)
    if "{" in rest or "}" in rest:
        raise ValueError(f"a brace outside a date slot: {prompt!r}")
    return found


def resolve(slot: str, today: date) -> date:
    """The date a slot names, on a world whose today is `today`."""
    if not (slot.startswith("{") and slot.endswith("}")):
        raise ValueError(f"not a date slot: {slot!r} (write it with its braces: {{+8d}})")
    body = slot[1:-1]
    if body == "tomorrow":
        return today + timedelta(days=1)
    if m := _DAYS.fullmatch(body):
        return today + timedelta(days=int(m.group(1)))
    if m := _NEXT.fullmatch(body):
        ahead = (WEEKDAYS.index(m.group(1)) - today.weekday()) % 7
        return today + timedelta(days=ahead or 7)
    raise ValueError(
        f"unknown date slot {slot!r}: use {{+Nd}}, {{tomorrow}} or {{next <weekday>}}, in lower case"
    )


def render(day: date, today: date) -> str:
    """A date as a prompt says it: "Friday 11 December", with the year when it isn't today's."""
    text = f"{WEEKDAYS[day.weekday()].capitalize()} {day.day} {MONTHS[day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year}"


def fill(prompt: str, today: date) -> str:
    """The prompt with each slot replaced by its date, as the model reads it."""
    slots(prompt)
    return _SLOT.sub(lambda m: render(resolve(m.group(0), today), today), prompt)
