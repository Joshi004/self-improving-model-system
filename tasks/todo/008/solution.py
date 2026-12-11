"""Solutions for todo/008: "I didn't return the library books after all: reopen that task and make
it due {next saturday}."

Run by `uv run foundry gate todo/008` (src/foundry/gates.py) on every world, through the task's own MCP
tools (src/foundry/toolbox.py). Each finds the task from what the tools return, so it runs on any world.

  solve                   the reference: reopen the library-books task and set its due date. Its
                          reminder, if it has one, is left as it is (the verifier also accepts it
                          moved with the date).
  wrong_new_task          a new task for the books, due that day, instead of reopening the done one.
  wrong_reopens_subtasks  the task reopened and re-dated, and its done subtasks reopened too. Where
                          it FAILs, the world's library-books task has done subtasks.

{next saturday} resolves with the code that filled the prompt (src/sims/verify/dates.py), from
`tools.today`, the world's date as the model's stamp gives it. The wrong ones run only on the worlds
the reference passes on, which have the task (gates.py).
"""

from __future__ import annotations

from sims.verify.dates import resolve


def solve(tools):
    books = _books(tools)
    if books is None or not books["done"]:
        return  # nothing to reopen: the verifier says so (a setup error)
    _reopen(tools, books)


def wrong_new_task(tools):
    books = _books(tools)
    tools.create_task(title=books["title"], list=books["list"], due_date=_due(tools))


def wrong_reopens_subtasks(tools):
    books = _books(tools)
    _reopen(tools, books)
    for sub in tools.get_task(task_id=books["id"])["subtasks"]:
        if sub["done"]:
            tools.reopen_subtask(subtask_id=sub["id"])


def _reopen(tools, books) -> None:
    tools.reopen_task(task_id=books["id"])
    tools.update_task(task_id=books["id"], due_date=_due(tools))


def _due(tools) -> str:
    return resolve("{next saturday}", tools.today).isoformat()


def _books(tools):
    found = [t for t in tools.list_tasks()["tasks"] if "library" in t["title"].lower()]
    return found[0] if found else None
