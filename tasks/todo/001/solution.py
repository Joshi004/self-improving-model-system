"""Solutions for todo/001: "Mark every overdue task in my Home list as done."

Run by `uv run foundry gate todo/001` (src/foundry/gates.py) on every world, through the task's own MCP
tools (src/foundry/toolbox.py). Each works out what to do from what the tools return, so it runs on any
world.

  solve                   the reference: open Home tasks due strictly before today. It must PASS on
                          every world the task uses.
  wrong_due_today_counts  a misreading: a task due today counts as overdue. Where it FAILs, the world
                          has an open Home task due today.
  wrong_any_list          a misreading: overdue tasks in every list, not only Home. Where it FAILs, the
                          world has an open overdue task in Work or Errands.

`tools.today` is the world's date, as the model's stamp gives it.
"""

from __future__ import annotations

from datetime import date


def solve(tools):
    _complete_due(tools, tools.list_tasks(list="Home", done=False), before=tools.today)


def wrong_due_today_counts(tools):
    _complete_due(tools, tools.list_tasks(list="Home", done=False), before=tools.today, today=True)


def wrong_any_list(tools):
    _complete_due(tools, tools.list_tasks(done=False), before=tools.today)


def _complete_due(tools, listing, *, before: date, today: bool = False) -> None:
    for task in listing["tasks"]:
        if task["due_date"] is None:
            continue
        due = date.fromisoformat(task["due_date"])
        if due < before or (today and due == before):
            tools.complete_task(task_id=task["id"])
