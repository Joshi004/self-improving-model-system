"""The world generator (worlds/generate.py): its files, the rules every world keeps, its word lists,
and what the worlds hold for each to-do task. No stack needed.

That every world loads and takes new rows is checked against the stack, in test_control.py.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from datetime import time
from pathlib import Path
from types import ModuleType

import pytest

WORLDS_DIR = Path(__file__).resolve().parents[1] / "worlds"
TAG = re.compile(r"^[a-z0-9][a-z0-9-]{0,29}$")  # db/schema.sql, tags_are_normal
SLOT = re.compile(r"\{[^}]*\}")


def _load_generator() -> ModuleType:
    """worlds/ is not a package: load generate.py from its path."""
    spec = importlib.util.spec_from_file_location(
        "todo_world_generator", WORLDS_DIR / "generate.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


gen = _load_generator()
WORDS = gen.load_words()
WORLDS = gen.generate(WORDS)
BY_NAME = {w.name: w for w in WORLDS}


# --- the files --------------------------------------------------------------------------------


@pytest.mark.parametrize("name", BY_NAME)
def test_each_world_file_is_what_the_generator_writes(name):
    """Byte for byte: a world changes only through the generator or its word lists."""
    committed = (WORLDS_DIR / f"{name}.sql").read_text(encoding="utf-8")
    assert committed == gen.to_sql(BY_NAME[name]), (
        f"worlds/{name}.sql differs: run `uv run python envs/todo/worlds/generate.py`"
    )


def test_a_world_alone_is_the_same_as_in_a_full_run():
    assert gen.to_sql(gen.make_world(7, gen.load_words())) == gen.to_sql(BY_NAME["w007"])


def test_the_generator_writes_w001_to_w049_and_leaves_w000():
    assert sorted(BY_NAME) == [f"w{n:03d}" for n in range(1, 50)]
    assert "generated" not in (WORLDS_DIR / "w000.sql").read_text(encoding="utf-8").splitlines()[0]


def test_draws_never_change():
    """sha256, not `random`: these numbers are the same on every machine and Python version. If
    this fails, every world changes."""
    d = gen.Draws(1, "pin")
    assert [d.unit() for _ in range(3)] == [
        0.4725860950242444,
        0.6156949515159443,
        0.9798667737304618,
    ]
    d = gen.Draws(1, "pin")
    assert [d.between(1, 100) for _ in range(5)] == [48, 62, 98, 63, 2]


# --- the rules every world keeps --------------------------------------------------------------


def test_clocks_differ_spread_over_two_years_and_every_weekday():
    days = [w.today for w in WORLDS]
    assert len(set(days)) == len(days)
    assert {d.year for d in days} == {2026, 2027}
    weekdays = [w.clock.weekday() for w in WORLDS]
    assert all(weekdays.count(day) == 7 for day in range(7))


@pytest.mark.parametrize("name", BY_NAME)
def test_world_rules(name):
    world = BY_NAME[name]
    clock = world.clock
    assert time(7) <= clock.time() <= time(21) and clock.second == 0
    assert gen.LISTS == ("Work", "Home", "Errands")
    assert {t.list for t in world.tasks} <= set(gen.LISTS)

    titles = [t.title for t in world.tasks]
    assert len(set(titles)) == len(titles), "a title twice in one world"
    task_ids = [t.id for t in world.tasks]
    step_ids = [s.id for t in world.tasks for s in t.subtasks]
    assert task_ids == sorted(set(task_ids)) and min(task_ids) > 0
    assert len(set(step_ids)) == len(step_ids) and all(i > 0 for i in step_ids)

    for t in world.tasks:
        assert 1 <= len(t.title) <= 200 and "{" not in t.title + t.notes
        assert len(t.tags) <= 10 and all(TAG.match(tag) for tag in t.tags)
        assert t.priority in ("low", "medium", "high")
        assert all(1 <= len(s.title) <= 200 and "{" not in s.title for s in t.subtasks)
        if t.remind_at is not None:
            assert t.remind_at.second == 0
        # the hidden timestamps, as the backend would have written them
        assert t.created_at < clock
        assert (t.completed_at is not None) == t.done
        if t.done:
            assert t.created_at < t.completed_at < clock
        assert t.updated_at == (t.completed_at or t.created_at)


@pytest.mark.parametrize("name", BY_NAME)
def test_named_items_keep_what_their_prompts_rely_on(name):
    world = BY_NAME[name]
    for role in ("birthday_gift", "dry_cleaning", "library_books"):
        assert sum(t.role == role for t in world.tasks) <= 1
    # only the named items use the reserved words
    assert all(not gen.RESERVED.search(t.title) for t in world.tasks if not t.role)
    if gift := world.role("birthday_gift"):  # todo/005: moved to Home, given "Wrap it"
        assert gift.list != "Home" and not gift.done
        assert not any("wrap" in s.title.lower() for s in gift.subtasks)
    if cleaning := world.role("dry_cleaning"):  # todo/007: swap the ticket's last two digits
        found = re.fullmatch(r"Ticket (\d{4})\. \S.*", cleaning.notes)
        assert found and found[1][2] != found[1][3], cleaning.notes
    if books := world.role("library_books"):  # todo/008: reopen it
        assert books.done


# --- the word lists ---------------------------------------------------------------------------


def _ordinary_texts():
    for lst, entries in WORDS.lists.items():
        for e in entries:
            yield lst, e.title, (e.title, *e.notes, *e.subtasks)


def test_titles_are_unique_across_the_lists():
    titles = [title for _, title, _ in _ordinary_texts()]
    assert len(set(titles)) == len(titles)


def test_reserved_words_are_only_in_the_named_items():
    for lst, title, texts in _ordinary_texts():
        for text in texts:
            assert not gen.RESERVED.search(text), f"{lst}: {title!r}: {text!r}"
    for role, spec in WORDS.named.items():
        for title in spec["titles"]:
            assert gen.RESERVED.search(title), f"{role}: {title!r} is not covered by RESERVED"


def test_entry_tags_fit_the_schema_and_leave_urgent_to_the_generator():
    tags = [tag for entries in WORDS.lists.values() for e in entries for tag in e.tags]
    tags += [tag for spec in WORDS.named.values() for tag in spec.get("tags", ())]
    assert all(TAG.match(tag) for tag in tags)
    assert gen.URGENT not in tags


def test_only_the_name_slot_and_no_backslashes():
    texts = [text for _, _, texts in _ordinary_texts() for text in texts]
    for spec in WORDS.named.values():
        for key in ("titles", "notes", "subtasks", "tails"):
            texts += spec.get(key, [])
    texts += WORDS.people
    for text in texts:
        assert set(SLOT.findall(text)) <= {"{name}"}, text
        assert "\\" not in text, text


def test_checklists_have_at_least_two_steps():
    pools = [e.subtasks for entries in WORDS.lists.values() for e in entries if e.subtasks]
    pools += [spec["subtasks"] for spec in WORDS.named.values() if "subtasks" in spec]
    assert all(len(pool) >= 2 for pool in pools)
    assert not any("wrap" in step.lower() for step in WORDS.named["birthday_gift"]["subtasks"])


def test_each_list_has_twice_the_entries_a_world_takes_from_it():
    """So two worlds share only part of their titles."""
    for lst, entries in WORDS.lists.items():
        most = max(sum(t.list == lst and not t.role for t in w.tasks) for w in WORLDS)
        assert len(entries) >= 2 * most, f"{lst}: {len(entries)} entries, a world takes {most}"


def test_people_are_unique_first_names():
    assert len(set(WORDS.people)) == len(WORDS.people)
    assert all(re.fullmatch(r"[A-Z][a-z]+", p) for p in WORDS.people)


# --- what the worlds hold for each to-do task -------------------------------------------------


@pytest.mark.parametrize("check", gen.COVERAGE, ids=lambda c: f"{c.tasks}: {c.what}")
def test_coverage(check):
    """D16 needs 10 usable worlds per task; the minimums leave room for the gate to drop some."""
    count = sum(check.holds(w) for w in WORLDS)
    assert count >= check.minimum, f"{check.what}: {count} worlds, at least {check.minimum}"


def test_every_third_world_is_large():
    for w in WORLDS:
        assert (len(w.tasks) >= 30) == (w.number % 3 == 0), (w.name, len(w.tasks))
        assert len(w.tasks) <= 40
