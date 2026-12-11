"""The task format (src/foundry/task.py): todo/001 loads, malformed task.yaml files are refused
with the field named, and the task hash follows task.yaml and verifier.py only. No Docker needed."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from foundry.task import RunSettings, TaskError, load_task, task_hash

VALID: dict[str, Any] = {
    "id": "demo/001",
    "env": "demo",
    "prompt": "Do the thing.",
    "doors": ["mcp"],
    "tools": ["demo__list", "demo__do"],
    "run": {"defer": True, "max_tool_rounds": 10},
    "tags": ["example"],
}


def make_task(root: Path, content: Any = VALID, folder: str = "demo/001") -> Path:
    """A fake SIMS tree under root: envs/demo/ and tasks/<folder>/ with its four files."""
    (root / "envs" / "demo").mkdir(parents=True, exist_ok=True)
    task_dir = root / "tasks" / folder
    task_dir.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else yaml.safe_dump(content, sort_keys=False)
    (task_dir / "task.yaml").write_text(text)
    (task_dir / "verifier.py").write_text("def verify(conn, world):\n    return world.check([])\n")
    (task_dir / "task.md").write_text("# demo/001\n")
    (task_dir / "gates.json").write_text("{}\n")
    return task_dir


def changed(**fields: Any) -> dict[str, Any]:
    return {**VALID, **fields}


def without(field: str) -> dict[str, Any]:
    return {k: v for k, v in VALID.items() if k != field}


# --- the real task ---------------------------------------------------------------------------


def test_todo_001_loads() -> None:
    task = load_task("todo/001")
    assert task.id == "todo/001"
    assert task.env == "todo"
    assert task.prompt == "Mark every overdue task in my Home list as done."
    assert task.doors == ("mcp",)
    assert set(task.tools) == {
        "todo__list_tasks",
        "todo__complete_task",
        "todo__create_task",
        "todo__update_task",
        "todo__delete_task",
    }
    assert task.run == RunSettings(defer=True, max_tool_rounds=10)
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", task.hash)


def test_a_valid_fake_task_loads(tmp_path: Path) -> None:
    make_task(tmp_path)
    task = load_task("demo/001", root=tmp_path)
    assert task.tools == ("demo__list", "demo__do")
    assert task.dir == tmp_path / "tasks" / "demo" / "001"


def test_tags_may_be_empty(tmp_path: Path) -> None:
    make_task(tmp_path, changed(tags=[]))
    assert load_task("demo/001", root=tmp_path).tags == ()


def test_a_prompt_with_date_slots_loads_as_written(tmp_path: Path) -> None:
    make_task(tmp_path, changed(prompt="Due {+8d}, or {next saturday} at the latest."))
    assert load_task("demo/001", root=tmp_path).prompt == (
        "Due {+8d}, or {next saturday} at the latest."
    )


# --- refusals --------------------------------------------------------------------------------

REFUSED = [
    ("unknown-field", changed(version=1), "version: unknown field"),
    ("missing-prompt", without("prompt"), "prompt: missing"),
    ("missing-run", without("run"), "run: missing"),
    ("empty-prompt", changed(prompt="  "), "prompt: must be a non-empty string"),
    ("prompt-not-text", changed(prompt=42), "prompt: must be a non-empty string"),
    ("unknown-slot", changed(prompt="Due {next week}."), "prompt: unknown date slot '{next week}'"),
    ("stray-brace", changed(prompt="Due {+8d."), "prompt: a brace outside a date slot"),
    ("id-not-folder", changed(id="demo/002"), "id: is 'demo/002' but the folder says 'demo/001'"),
    ("env-not-folder", changed(env="other", tools=["other__list"]), "env: is 'other'"),
    ("unknown-door", changed(doors=["mcp", "exec"]), "doors: 'exec' is not a known door"),
    ("no-doors", changed(doors=[]), "doors: must be a non-empty list"),
    ("tool-search-listed", changed(tools=["demo__list", "tool_search"]), "tools: 'tool_search'"),
    (
        "duplicate-tool",
        changed(tools=["demo__list", "demo__list"]),
        "tools: listed twice: demo__list",
    ),
    ("tool-without-prefix", changed(tools=["list"]), "tools: 'list' must start with 'demo__'"),
    ("no-tools", changed(tools=[]), "tools: must be a non-empty list"),
    ("unknown-run-field", changed(run={**VALID["run"], "budget": 5}), "run.budget: unknown field"),
    ("missing-run-field", changed(run={"defer": True}), "run.max_tool_rounds: missing"),
    ("defer-not-bool", changed(run={"defer": "yes", "max_tool_rounds": 10}), "run.defer"),
    ("zero-rounds", changed(run={"defer": True, "max_tool_rounds": 0}), "run.max_tool_rounds"),
    ("bool-rounds", changed(run={"defer": True, "max_tool_rounds": True}), "run.max_tool_rounds"),
    ("duplicate-tag", changed(tags=["a", "a"]), "tags: listed twice: a"),
    ("not-a-mapping", "- just\n- a list\n", "the file must be a mapping"),
    ("empty-file", "", "the file must be a mapping"),
    ("bad-yaml", "id: [unclosed\n", "not valid YAML"),
]


@pytest.mark.parametrize("content, message", [p[1:] for p in REFUSED], ids=[p[0] for p in REFUSED])
def test_refused(tmp_path: Path, content: Any, message: str) -> None:
    make_task(tmp_path, content)
    with pytest.raises(TaskError) as err:
        load_task("demo/001", root=tmp_path)
    assert message in str(err.value)
    assert "tasks/demo/001/task.yaml" in str(err.value)


def test_yaml_yes_is_not_a_string(tmp_path: Path) -> None:
    # YAML 1.1 reads an unquoted `yes` as true: the type check catches it
    text = yaml.safe_dump(VALID, sort_keys=False).replace("- example", "- yes")
    make_task(tmp_path, text)
    with pytest.raises(TaskError, match="tags: must be a non-empty string"):
        load_task("demo/001", root=tmp_path)


def test_env_folder_must_exist(tmp_path: Path) -> None:
    make_task(
        tmp_path, changed(id="ghost/001", env="ghost", tools=["ghost__x"]), folder="ghost/001"
    )
    with pytest.raises(TaskError, match="no envs/ghost/ folder"):
        load_task("ghost/001", root=tmp_path)


def test_missing_task_yaml(tmp_path: Path) -> None:
    with pytest.raises(TaskError, match="not found"):
        load_task("demo/001", root=tmp_path)


def test_missing_verifier(tmp_path: Path) -> None:
    task_dir = make_task(tmp_path)
    (task_dir / "verifier.py").unlink()
    with pytest.raises(TaskError, match="no verifier.py"):
        load_task("demo/001", root=tmp_path)


# --- the hash --------------------------------------------------------------------------------


def test_hash_is_stable(tmp_path: Path) -> None:
    task_dir = make_task(tmp_path)
    assert task_hash(task_dir) == task_hash(task_dir) == load_task("demo/001", root=tmp_path).hash


@pytest.mark.parametrize("name", ["task.yaml", "verifier.py"])
def test_hash_follows_the_files_that_decide_an_attempt(tmp_path: Path, name: str) -> None:
    task_dir = make_task(tmp_path)
    before = task_hash(task_dir)
    with (task_dir / name).open("a") as f:
        f.write("# edited\n")
    assert task_hash(task_dir) != before


@pytest.mark.parametrize("name", ["task.md", "gates.json", "solution.py", "worlds.json"])
def test_hash_ignores_files_for_people_and_gates(tmp_path: Path, name: str) -> None:
    task_dir = make_task(tmp_path)
    before = task_hash(task_dir)
    (task_dir / name).write_text("something else entirely\n")
    assert task_hash(task_dir) == before
