"""A task as data: `tasks/<env>/<id>/task.yaml`, checked, with its hash.

A task folder holds:
  task.yaml    what the model is given and may use (read here)
  verifier.py  how the end state is judged (run by the env's control door)
  gates.json   cases that prove the verifier right on w000 (gate rule 1, src/foundry/gates.py)
  solution.py  the reference solution and wrong ones, run on every world by `foundry gate` (3.4d)
  worlds.json  written by `foundry gate`: the worlds the task may use, and their traps
  task.md      for people: intent, traps, answer key

The task hash fingerprints task.yaml and verifier.py, the two files that change what the model
sees or how it is judged. Every attempt records it, so attempts can be grouped by the exact task
they ran. task.md, gates.json, solution.py and worlds.json do not change an attempt, so they are not
in it (worlds.json records the hashes of what it was computed from, task.hash among them).

Only Foundry control reads task.yaml; the runner gets what it needs through spec.json (2.2).
"""

from __future__ import annotations

import fnmatch
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from sims.verify.dates import slots

ROOT = Path(__file__).resolve().parents[2]

FIELDS = ("id", "env", "prompt", "doors", "tools", "run", "tags")
RUN_FIELDS = ("defer", "max_tool_rounds")
# the doors built so far; browser, exec and files come with the phases that add those tasks
DOORS = frozenset({"mcp"})
# tools the harness adds itself: the runner allows them, a task never lists them
HARNESS_TOOLS = frozenset({"tool_search"})
# the files that decide an attempt, in hashing order
HASHED_FILES = ("task.yaml", "verifier.py")


class TaskError(ValueError):
    """A task folder or task.yaml that does not follow the format."""


@dataclass(frozen=True)
class RunSettings:
    # McpPlugin's deferred tools: names first, schemas through tool_search
    defer: bool
    # the harness's round limit for one attempt
    max_tool_rounds: int


@dataclass(frozen=True)
class Task:
    id: str
    env: str
    prompt: str
    doors: tuple[str, ...]
    tools: tuple[str, ...]
    run: RunSettings
    tags: tuple[str, ...]
    dir: Path
    # sha256 over task.yaml and verifier.py: `sha256:<hex>`
    hash: str


def load_task(task_id: str, root: Path = ROOT) -> Task:
    """Reads and checks tasks/<task_id>/task.yaml under root."""
    folder = root / "tasks" / task_id
    file = folder / "task.yaml"
    where = f"tasks/{task_id}/task.yaml"
    if not file.is_file():
        raise TaskError(f"{where}: not found")
    try:
        raw = yaml.safe_load(file.read_text(encoding="utf-8"))
    except yaml.YAMLError as err:
        raise TaskError(f"{where}: not valid YAML: {err}") from err

    fields = parse_task(raw, where)
    expected_id = f"{folder.parent.name}/{folder.name}"
    if fields["id"] != expected_id:
        raise TaskError(f"{where}: id: is {fields['id']!r} but the folder says {expected_id!r}")
    if fields["env"] != folder.parent.name:
        raise TaskError(
            f"{where}: env: is {fields['env']!r} but the folder says {folder.parent.name!r}"
        )
    if not (root / "envs" / fields["env"]).is_dir():
        raise TaskError(f"{where}: env: no envs/{fields['env']}/ folder")

    return Task(**fields, dir=folder, hash=task_hash(folder))


def parse_task(raw: Any, where: str) -> dict[str, Any]:
    """Checks task.yaml's content; each error names the file and the field."""
    top = _mapping(raw, FIELDS, where, "the file")
    env = _text(top["env"], where, "env")
    tools = _unique_texts(top["tools"], where, "tools", allow_empty=False)
    for tool in tools:
        if tool in HARNESS_TOOLS:
            raise TaskError(f"{where}: tools: {tool!r} is added by the harness; do not list it")
        if not tool.startswith(f"{env}__"):
            raise TaskError(f"{where}: tools: {tool!r} must start with '{env}__'")
    doors = _unique_texts(top["doors"], where, "doors", allow_empty=False)
    for door in doors:
        if door not in DOORS:
            raise TaskError(
                f"{where}: doors: {door!r} is not a known door ({', '.join(sorted(DOORS))})"
            )

    run = _mapping(top["run"], RUN_FIELDS, where, "run")
    if not isinstance(run["defer"], bool):
        raise TaskError(f"{where}: run.defer: must be true or false")
    rounds = run["max_tool_rounds"]
    # bool is an int in Python: refuse it explicitly
    if isinstance(rounds, bool) or not isinstance(rounds, int) or rounds < 1:
        raise TaskError(f"{where}: run.max_tool_rounds: must be a whole number of 1 or more")

    prompt = _text(top["prompt"], where, "prompt")
    try:
        slots(prompt)  # date slots such as {+8d}, filled per world (src/sims/verify/dates.py)
    except ValueError as err:
        raise TaskError(f"{where}: prompt: {err}") from err

    return {
        "id": _text(top["id"], where, "id"),
        "env": env,
        "prompt": prompt,
        "doors": doors,
        "tools": tools,
        "run": RunSettings(defer=run["defer"], max_tool_rounds=rounds),
        "tags": _unique_texts(top["tags"], where, "tags", allow_empty=True),
    }


def task_hash(folder: Path) -> str:
    """sha256 over task.yaml and verifier.py: each file's name, length and raw bytes."""
    digest = hashlib.sha256()
    for name in HASHED_FILES:
        path = folder / name
        if not path.is_file():
            raise TaskError(f"{folder}: no {name}")
        data = path.read_bytes()
        digest.update(f"{name}\0{len(data)}\0".encode())
        digest.update(data)
    return f"sha256:{digest.hexdigest()}"


def task_ids(root: Path = ROOT) -> list[str]:
    return [f"{d.parent.name}/{d.name}" for d in task_dirs(root)]


def match_tasks(patterns: list[str], known: list[str]) -> list[str]:
    """Task ids matching any of the patterns, in id order; a pattern matching nothing is refused."""
    chosen: set[str] = set()
    for pattern in patterns:
        found = [t for t in known if fnmatch.fnmatchcase(t, pattern)]
        if not found:
            raise TaskError(f"{pattern!r}: matches no task (tasks: {', '.join(known)})")
        chosen.update(found)
    return sorted(chosen)


def task_dirs(root: Path = ROOT) -> list[Path]:
    """Every task folder: tasks/<env>/<id>/ holding a task.yaml or a verifier.py."""
    return sorted(
        d
        for d in (root / "tasks").glob("*/*")
        if d.is_dir() and ((d / "task.yaml").is_file() or (d / "verifier.py").is_file())
    )


# --- checks ------------------------------------------------------------------------------------


def _mapping(raw: Any, fields: tuple[str, ...], where: str, what: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise TaskError(f"{where}: {what} must be a mapping of {', '.join(fields)}")
    unknown = [str(k) for k in raw if k not in fields]
    if unknown:
        raise TaskError(f"{where}: {_field(what, unknown[0])}: unknown field")
    missing = [k for k in fields if k not in raw]
    if missing:
        raise TaskError(f"{where}: {_field(what, missing[0])}: missing")
    return raw


def _field(what: str, key: str) -> str:
    # top-level fields are named alone; nested ones with their parent (run.defer)
    return key if what == "the file" else f"{what}.{key}"


def _text(value: Any, where: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TaskError(f"{where}: {field}: must be a non-empty string")
    return value


def _unique_texts(value: Any, where: str, field: str, *, allow_empty: bool) -> tuple[str, ...]:
    if not isinstance(value, list) or (not value and not allow_empty):
        raise TaskError(f"{where}: {field}: must be a {'' if allow_empty else 'non-empty '}list")
    for item in value:
        _text(item, where, field)
    duplicates = sorted({item for item in value if value.count(item) > 1})
    if duplicates:
        raise TaskError(f"{where}: {field}: listed twice: {', '.join(duplicates)}")
    return tuple(value)
