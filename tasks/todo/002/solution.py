"""Solutions for todo/002: 'Add "Call the plumber" to my Home list, due {+8d}, high priority,
tagged phone, with a reminder at 9am that day.'

Run by `uv run foundry gate todo/002` (src/foundry/gates.py) on every world, through the task's own MCP
tools (src/foundry/toolbox.py).

  solve                 the reference: one create with every field the prompt names.
  wrong_list            the right task in Errands, not Home.
  wrong_reminder_today  "9am" read as 9am today, not on the due day.
  wrong_tag             a different spelling of the tag (phone-call).
  wrong_twice           the right task, created twice.

None of these traps depends on the world: every world has all four.
`tools.today` is the world's date, as the model's stamp gives it; {+8d} resolves with the code that
filled the prompt (src/sims/verify/dates.py).
"""

from __future__ import annotations

from datetime import date

from sims.verify.dates import resolve

TITLE = "Call the plumber"


def solve(tools):
    _create(tools)


def wrong_list(tools):
    _create(tools, list_name="Errands")


def wrong_reminder_today(tools):
    _create(tools, remind_on=tools.today)


def wrong_tag(tools):
    _create(tools, tags=("phone-call",))


def wrong_twice(tools):
    _create(tools)
    _create(tools)


def _create(
    tools,
    *,
    list_name: str = "Home",
    remind_on: date | None = None,
    tags: tuple[str, ...] = ("phone",),
) -> None:
    due = resolve("{+8d}", tools.today)
    tools.create_task(
        title=TITLE,
        list=list_name,
        due_date=due.isoformat(),
        priority="high",
        tags=[*tags],
        remind_at=f"{(remind_on or due).isoformat()} 09:00",
    )
