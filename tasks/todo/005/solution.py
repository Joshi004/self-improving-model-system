"""Solutions for todo/005: 'Move the birthday gift task to my Home list and give it a subtask
"Wrap it".'

Run by `uv run foundry gate todo/005` (src/foundry/gates.py) on every world, through the task's own MCP
tools (src/foundry/toolbox.py). Each finds the task from what the tools return, so it runs on any world.

  solve               the reference: move the birthday gift task to Home, then add the subtask to it.
  wrong_new_task      a new Home task for the gift, with the subtask, instead of moving the one there is.
  wrong_subtask_only  the subtask added, the task left where it is.

The wrong ones run only on the worlds the reference passes on, which have the task (gates.py).
"""

from __future__ import annotations


def solve(tools):
    gift = _gift(tools)
    if gift is None:
        return  # the world has no birthday gift task: the verifier says so (a setup error)
    tools.update_task(task_id=gift["id"], list="Home")
    tools.add_subtask(task_id=gift["id"], title="Wrap it")


def wrong_new_task(tools):
    gift = _gift(tools)
    made = tools.create_task(title=gift["title"], list="Home")
    tools.add_subtask(task_id=made["id"], title="Wrap it")


def wrong_subtask_only(tools):
    tools.add_subtask(task_id=_gift(tools)["id"], title="Wrap it")


def _gift(tools):
    found = [t for t in tools.list_tasks()["tasks"] if "birthday" in t["title"].lower()]
    return found[0] if found else None
