"""The to-do env's world generator (docs/implementation/phase-3.md, 3.4c).

    uv run python envs/todo/worlds/generate.py           # writes w001-w049, prints the coverage table
    uv run python envs/todo/worlds/generate.py --check   # writes nothing; exit 1 if a file would change

A world number goes in, one world file comes out, the same every time. w000 is hand-written and never
touched. The worlds are committed: a world changes only through a visible diff, and the env hash covers
them, so stacks restart when they change.

Where the variety comes from: the rules in this file and the word lists in words/. The world number only
picks among them. Every choice is a draw from `Draws`, which hashes "todo/w007/<part>/<i>" with sha256, so
the same world gives the same draws on any machine and any Python version. Each part of a world (its
clock, its size, each list's titles, each task, each situation) has its own draws: changing one rule
moves only what that rule decides, not the whole world.

How one world is made (`make_world`):
  1. the clock: a day in the world's own window of 2026-2027 (no two worlds share a date), and a minute
     between 07:00 and 21:00;
  2. the size: 30-40 tasks in every third world (w003, w006 ... w048: todo/011's long task), else 12-24;
  3. the named items the prompts mention (the birthday gift, the dry cleaning, the library books), each
     in about 9 worlds in 10 (words/named.yaml);
  4. ordinary tasks from words/<list>.yaml. Each entry is a whole task: its title with the notes, tags
     and subtasks written for it. Its due date, done, priority, tags, subtasks and reminder come by
     chance;
  5. the situations the to-do tasks need (NEEDS: Appendix A of the plan). Where chance did not make
     one, a task not yet claimed by an earlier situation is changed to make it, in most worlds;
  6. reminders, the timestamps no tool shows, and ids in the order the tasks were created.

COVERAGE counts, over all worlds, what each to-do task needs, and the generator prints it on every run.
envs/todo/tests/test_worlds.py holds the minimums, and the rules every world must keep.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, TypeVar

import yaml

HERE = Path(__file__).resolve().parent
WORDS_DIR = HERE / "words"
NUMBERS = range(1, 50)  # w001-w049; w000 is hand-written
LISTS = ("Work", "Home", "Errands")  # fixed, ids 1-3: the tools name them
FIRST_DAY = date(2026, 1, 1)
DAYS = 730  # the clocks fall in 2026-2027
EARLIEST, LATEST = 7 * 60, 21 * 60  # the clock's minute of the day: 07:00-21:00
SMALL, LARGE = (12, 24), (30, 40)  # tasks in a world; every third world is large
NAMED_P = 0.9  # how often each named item is in a world

# Ordinary tasks: how far away the due date is, and how often a task in that situation is done.
DUE = {"none": 18, "overdue": 20, "today": 7, "tomorrow": 8, "soon": 20, "later": 27}
DONE = {"none": 0.15, "overdue": 0.3, "today": 0.2, "tomorrow": 0.1, "soon": 0.1, "later": 0.05}
PRIORITY = {"low": 3, "medium": 4, "high": 2}
SUBTASK_STATES = {"all": 3, "some": 4, "none": 3}  # for an open task with a checklist
DONE_SUBTASK_STATES = {"all": 7, "some": 2, "none": 1}  # for a done one
REMINDER_TIMES = ("08:00", "09:00", "12:30", "17:00", "18:00", "19:30", "20:00")
ID_GAPS = {1: 6, 2: 2, 3: 1, 5: 1}  # ids skip a few, as if rows had been deleted

# Words that belong only to the named items (and to todo/002's "Call the plumber"), so a prompt that
# names one means exactly one task. No ordinary title, note or subtask may match.
RESERVED = re.compile(
    r"birthday|\bgifts?\b|\bpresents?\b|dry[ -]?clean|librar|\btickets?\b|plumber", re.IGNORECASE
)
# Never an entry tag: placed by chance and by NEEDS, so what todo/006 meets is known.
URGENT = "urgent"

T = TypeVar("T")


# --- draws -----------------------------------------------------------------------------------


class Draws:
    """The numbers for one part of one world. Draw i is sha256("todo/w007/<part>/<i>") read as a
    number in [0, 1): fixed forever, so no Python version or platform can change a world."""

    def __init__(self, world: int, part: str) -> None:
        self._key = f"todo/w{world:03d}/{part}"
        self._i = 0

    def unit(self) -> float:
        digest = hashlib.sha256(f"{self._key}/{self._i}".encode()).digest()
        self._i += 1
        return (int.from_bytes(digest[:8], "big") >> 11) / (1 << 53)

    def below(self, n: int) -> int:
        """0 … n-1."""
        return int(self.unit() * n)

    def between(self, low: int, high: int) -> int:
        """low … high, both included."""
        return low + self.below(high - low + 1)

    def chance(self, p: float) -> bool:
        return self.unit() < p

    def pick(self, items: Sequence[T]) -> T:
        return items[self.below(len(items))]

    def weighted(self, weights: dict[T, float]) -> T:
        x = self.unit() * sum(weights.values())
        for item, weight in weights.items():
            x -= weight
            if x < 0:
                return item
        return item

    def sample(self, items: Sequence[T], k: int) -> list[T]:
        """k different items, in the order drawn."""
        pool = list(items)
        return [pool.pop(self.below(len(pool))) for _ in range(k)]


# --- the word lists --------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One word-list entry: a task as written, before a world gives it dates and states."""

    title: str
    notes: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    subtasks: tuple[str, ...] = ()  # a checklist pool, used from the top


@dataclass(frozen=True)
class Words:
    lists: dict[str, list[Entry]]  # Work, Home, Errands
    named: dict[str, dict[str, Any]]  # birthday_gift, dry_cleaning, library_books
    people: list[str]


def _entry(raw: dict[str, Any]) -> Entry:
    return Entry(
        title=raw["title"],
        notes=tuple(raw.get("notes", ())),
        tags=tuple(raw.get("tags", ())),
        subtasks=tuple(raw.get("subtasks", ())),
    )


def load_words(folder: Path = WORDS_DIR) -> Words:
    def read(name: str) -> Any:
        return yaml.safe_load((folder / name).read_text(encoding="utf-8"))

    return Words(
        lists={lst: [_entry(e) for e in read(f"{lst.lower()}.yaml")] for lst in LISTS},
        named=read("named.yaml"),
        people=read("people.yaml"),
    )


# --- a world ---------------------------------------------------------------------------------


@dataclass
class Subtask:
    title: str
    done: bool
    id: int = 0


@dataclass
class Task:
    list: str
    title: str
    entry: Entry  # where it came from: its checklist pool
    person: str  # who {name} is in its title, notes and subtasks
    role: str = ""  # birthday_gift, dry_cleaning or library_books for the named items
    notes: str = ""
    due: date | None = None
    done: bool = False
    priority: str = "medium"
    tags: set[str] = field(default_factory=set)
    subtasks: list[Subtask] = field(default_factory=list)
    reminder: tuple[str, int, str] | None = None  # ("due" or "today", days from it, "HH:MM")
    claimed: bool = False  # a named item, or a situation's task: later situations leave it alone
    # set last, by finish()
    id: int = 0
    remind_at: datetime | None = None
    created_at: datetime | None = None
    completed_at: datetime | None = None
    updated_at: datetime | None = None

    def fill(self, text: str) -> str:
        return text.replace("{name}", self.person)


@dataclass
class World:
    number: int
    clock: datetime
    tasks: list[Task]  # by id

    @property
    def name(self) -> str:
        return f"w{self.number:03d}"

    @property
    def today(self) -> date:
        return self.clock.date()

    @property
    def tomorrow(self) -> date:
        return self.today + timedelta(days=1)

    def role(self, role: str) -> Task | None:
        return next((t for t in self.tasks if t.role == role), None)


def make_world(number: int, words: Words) -> World:
    clock = draw_clock(number)
    today = clock.date()
    tasks = named_items(number, words, today)
    sizes = list_sizes(number, len(tasks))
    for lst in LISTS:
        tasks += ordinary_tasks(number, words, lst, sizes[lst], today)
    for need in NEEDS:
        need.meet(number, tasks, today)
    finish(number, tasks, clock)
    return World(number, clock, sorted(tasks, key=lambda t: t.id))


def draw_clock(number: int) -> datetime:
    """A day inside the world's own window of the two years, so dates never repeat and spread over
    both years, on weekday (number - 1) % 7, so every weekday has 7 worlds; any minute from 07:00
    to 21:00. (A window is 14-15 days long, so it holds every weekday twice.)"""
    d = Draws(number, "clock")
    count = len(NUMBERS)
    start, end = (number - 1) * DAYS // count, number * DAYS // count
    window = [FIRST_DAY + timedelta(days=i) for i in range(start, end)]
    day = d.pick([day for day in window if day.weekday() == (number - 1) % 7])
    return datetime.combine(day, time()) + timedelta(minutes=d.between(EARLIEST, LATEST))


def list_sizes(number: int, named: int) -> dict[str, int]:
    """How many ordinary tasks each list gets: at least 3, the rest shared by uneven weights."""
    d = Draws(number, "size")
    total = d.between(*(LARGE if number % 3 == 0 else SMALL))
    weights = {lst: 0.8 + 0.4 * d.unit() for lst in LISTS}
    sizes = dict.fromkeys(LISTS, 3)
    for _ in range(max(total - named, 3 * len(LISTS)) - 3 * len(LISTS)):
        sizes[d.weighted(weights)] += 1
    return sizes


def draw_task(d: Draws, lst: str, entry: Entry, title: str, today: date, words: Words) -> Task:
    """A task from an entry, its states by chance."""
    task = Task(list=lst, title="", entry=entry, person=d.pick(words.people))
    task.title = task.fill(title)
    if entry.notes and d.chance(0.5):
        task.notes = task.fill(d.pick(entry.notes))
    situation = d.weighted(DUE)
    task.due = due_date(d, situation, today)
    task.done = d.chance(DONE[situation])
    task.priority = d.weighted(PRIORITY)
    if entry.tags and d.chance(0.7):
        task.tags = set(d.sample(entry.tags, d.between(1, len(entry.tags))))
    if d.chance(0.08):
        task.tags.add(URGENT)
    if len(entry.subtasks) >= 2 and d.chance(0.3):
        states = DONE_SUBTASK_STATES if task.done else SUBTASK_STATES
        set_subtasks(d, task, d.weighted(states))
    if task.due is not None and d.chance(0.25):
        task.reminder = ("due", d.weighted({0: 3, -1: 2}), d.pick(REMINDER_TIMES))
    elif task.due is None and d.chance(0.05):
        task.reminder = ("today", d.between(-3, 10), d.pick(REMINDER_TIMES))
    return task


def due_date(d: Draws, situation: str, today: date) -> date | None:
    if situation == "none":
        return None
    if situation == "overdue":
        days = -d.between(1, 14)
    elif situation == "today":
        days = 0
    elif situation == "tomorrow":
        days = 1
    elif situation == "soon":
        days = d.between(2, 7)
    else:
        days = d.between(8, 45)
    return today + timedelta(days=days)


def set_subtasks(d: Draws, task: Task, state: str) -> None:
    """2-4 steps from the top of the entry's pool: all done, some done (from the top), or none."""
    pool = task.entry.subtasks
    k = d.between(2, min(4, len(pool)))
    done = {"all": k, "none": 0, "some": d.between(1, k - 1)}[state]
    task.subtasks = [Subtask(task.fill(title), i < done) for i, title in enumerate(pool[:k])]


def named_items(number: int, words: Words, today: date) -> list[Task]:
    """The items Appendix A's prompts name, each at most once, each claimed (no situation changes
    them)."""
    tasks = []
    for role, spec in words.named.items():
        d = Draws(number, f"named/{role}")
        if not d.chance(NAMED_P):
            continue
        entry = Entry(
            title=role,
            notes=tuple(spec.get("notes", ())),
            tags=tuple(spec.get("tags", ())),
            subtasks=tuple(spec.get("subtasks", ())),
        )
        task = draw_task(d, d.weighted(spec["lists"]), entry, d.pick(spec["titles"]), today, words)
        task.role, task.claimed = role, True
        if role == "birthday_gift":  # todo/005: open, and the birthday still ahead
            task.done = False
            task.due = today + timedelta(days=d.between(2, 25))
        elif role == "dry_cleaning":  # todo/007: "Ticket NNNN." and more text; open
            task.notes = f"Ticket {ticket(d)}. {task.fill(d.pick(spec['tails']))}"
            task.done = False
            task.subtasks = []
        elif role == "library_books":  # todo/008: done, usually with its checklist done too
            task.done = True
            task.due = today - timedelta(days=d.between(1, 10))
            task.subtasks = []
            if d.chance(0.8):
                set_subtasks(d, task, "all")
        tasks.append(task)
    return tasks


def ticket(d: Draws) -> str:
    """Four digits whose last two differ, so swapping them (todo/007) changes the number."""
    last = d.below(10)
    other = d.pick([digit for digit in range(10) if digit != last])
    return f"{d.between(10, 99)}{other}{last}"


def ordinary_tasks(number: int, words: Words, lst: str, count: int, today: date) -> list[Task]:
    entries = Draws(number, f"titles/{lst}").sample(words.lists[lst], count)
    return [
        draw_task(Draws(number, f"task/{e.title}"), lst, e, e.title, today, words) for e in entries
    ]


# --- the situations the to-do tasks need -----------------------------------------------------


def overdue(t: Task, today: date) -> bool:
    return t.due is not None and t.due < today


def reminder_at(t: Task, today: date) -> datetime | None:
    if t.reminder is None:
        return None
    base, days, hhmm = t.reminder
    start = t.due if base == "due" else today
    if start is None:
        return None
    return datetime.combine(start + timedelta(days=days), time.fromisoformat(hhmm))


@dataclass(frozen=True)
class Need:
    """A situation some to-do task needs (or a trap it should meet): if no task shows it, one
    unclaimed task in `lists` that `fits` is changed by `make`, with probability p."""

    key: str
    p: float
    lists: tuple[str, ...]
    shows: Callable[[Task, date], bool]
    make: Callable[[Draws, Task, date], None]
    fits: Callable[[Task], bool] = lambda t: True

    def meet(self, number: int, tasks: list[Task], today: date) -> None:
        shown = next((t for t in tasks if self.shows(t, today)), None)
        if shown is not None:
            shown.claimed = True
            return
        d = Draws(number, f"need/{self.key}")
        if not d.chance(self.p):
            return
        free = [t for t in tasks if not t.claimed and t.list in self.lists and self.fits(t)]
        if free:
            task = d.pick(free)
            self.make(d, task, today)
            task.claimed = True


def _days(today: date, days: int) -> date:
    return today + timedelta(days=days)


def _overdue_open(d: Draws, t: Task, today: date) -> None:
    t.due, t.done = _days(today, -d.between(1, 14)), False


def _overdue_done(d: Draws, t: Task, today: date) -> None:
    t.due, t.done = _days(today, -d.between(1, 14)), True


def _due_today_open(d: Draws, t: Task, today: date) -> None:
    t.due, t.done = today, False


def _due_tomorrow(done: bool) -> Callable[[Draws, Task, date], None]:
    def make(d: Draws, t: Task, today: date) -> None:
        t.due, t.done = _days(today, 1), done

    return make


def _tomorrow_reminder_elsewhen(d: Draws, t: Task, today: date) -> None:
    """Due tomorrow with a reminder that is not todo/010's 08:00 tomorrow."""
    t.due, t.done = _days(today, 1), False
    t.reminder = d.pick([("due", 0, "09:00"), ("due", 0, "17:00"), ("due", -1, "19:30")])


def _done_with_checklist(d: Draws, t: Task, today: date) -> None:
    t.done = True
    if not t.subtasks and len(t.entry.subtasks) >= 2 and d.chance(0.6):
        set_subtasks(d, t, "all")


def _checklist(state: str) -> Callable[[Draws, Task, date], None]:
    def make(d: Draws, t: Task, today: date) -> None:
        t.done = False
        set_subtasks(d, t, state)

    return make


def _urgent(d: Draws, t: Task, today: date) -> None:
    t.tags.add(URGENT)


def _all_steps_done(t: Task) -> bool:
    return bool(t.subtasks) and all(s.done for s in t.subtasks)


def _some_steps_done(t: Task) -> bool:
    return any(s.done for s in t.subtasks) and not all(s.done for s in t.subtasks)


def _has_pool(t: Task) -> bool:
    return len(t.entry.subtasks) >= 2


# In order: what most to-do tasks need first, then the traps. A task one situation changes or
# shows is claimed, so a later one can't undo it.
NEEDS: tuple[Need, ...] = (
    # todo/001, 003: open overdue Home tasks; 003: and in another list
    Need("home-overdue-open", 0.9, ("Home",),
         lambda t, today: t.list == "Home" and not t.done and overdue(t, today), _overdue_open),
    Need("overdue-open-elsewhere", 0.85, ("Work", "Errands"),
         lambda t, today: t.list != "Home" and not t.done and overdue(t, today), _overdue_open),
    # todo/004: a done Errands task, ideally with its checklist
    Need("errands-done", 0.85, ("Errands",),
         lambda t, today: t.list == "Errands" and t.done, _done_with_checklist),
    # todo/006: a done task tagged urgent
    Need("done-urgent", 0.85, LISTS,
         lambda t, today: t.done and URGENT in t.tags, _urgent, fits=lambda t: t.done),
    # todo/009: an open task whose checklist is all done
    Need("open-all-steps-done", 0.85, LISTS,
         lambda t, today: not t.done and _all_steps_done(t), _checklist("all"), fits=_has_pool),
    # todo/010: an open task due tomorrow
    Need("open-due-tomorrow", 0.85, LISTS,
         lambda t, today: not t.done and t.due == _days(today, 1), _due_tomorrow(False)),
    # traps
    Need("home-due-today-open", 0.5, ("Home",),  # 001, 003: due today is not overdue
         lambda t, today: t.list == "Home" and not t.done and t.due == today, _due_today_open),
    Need("home-overdue-done", 0.5, ("Home",),  # 001, 003: overdue but already done
         lambda t, today: t.list == "Home" and t.done and overdue(t, today), _overdue_done),
    Need("errands-open-all-steps-done", 0.4, ("Errands",),  # 004: open, though its steps are done
         lambda t, today: t.list == "Errands" and not t.done and _all_steps_done(t),
         _checklist("all"), fits=_has_pool),
    Need("open-urgent", 0.7, LISTS,  # 006: urgent but not finished
         lambda t, today: not t.done and URGENT in t.tags, _urgent, fits=lambda t: not t.done),
    Need("open-some-steps-done", 0.7, LISTS,  # 009: some steps still open
         lambda t, today: not t.done and _some_steps_done(t), _checklist("some"), fits=_has_pool),
    Need("tomorrow-reminder-elsewhen", 0.4, LISTS,  # 010: a reminder already set, another time
         lambda t, today: not t.done and t.due == _days(today, 1)
         and reminder_at(t, today) not in (None, datetime.combine(_days(today, 1), time(8))),
         _tomorrow_reminder_elsewhen),
    Need("done-due-tomorrow", 0.3, LISTS,  # 010: due tomorrow but already done
         lambda t, today: t.done and t.due == _days(today, 1), _due_tomorrow(True)),
)  # fmt: skip


# --- the rest: reminders, timestamps, ids ----------------------------------------------------


def finish(number: int, tasks: list[Task], clock: datetime) -> None:
    """Reminders from their plan; the timestamps no tool shows (created before the due date and
    the clock; done tasks completed between then and the clock, as the backend would write them);
    then ids in the order the tasks were created, so list_tasks shows the oldest first."""
    today = clock.date()
    for t in tasks:
        t.remind_at = reminder_at(t, today)
        d = Draws(number, f"times/{t.title}")
        anchor = min(t.due, today) if t.due else today
        day = anchor - timedelta(days=d.between(1, 40))
        t.created_at = datetime.combine(day, time()) + timedelta(minutes=d.between(7 * 60, 22 * 60))
        if t.done:  # a daytime minute between created and the clock
            days = (today - t.created_at.date()).days
            done_day = t.created_at.date() + timedelta(days=d.between(0, days))
            done = datetime.combine(done_day, time()) + timedelta(
                minutes=d.between(7 * 60, 22 * 60)
            )
            if done <= t.created_at:
                done = t.created_at + timedelta(minutes=d.between(10, 120))
            if done >= clock:
                done = clock - timedelta(minutes=d.between(5, 60))
            t.completed_at = done
        t.updated_at = t.completed_at or t.created_at
    d = Draws(number, "ids")
    next_id = d.between(1, 400)
    for t in sorted(tasks, key=lambda t: (t.created_at, t.title)):
        t.id = next_id
        next_id += d.weighted(ID_GAPS)
    next_id = d.between(1, 400)
    for t in sorted(tasks, key=lambda t: t.id):
        for s in t.subtasks:
            s.id = next_id
            next_id += d.weighted(ID_GAPS)


# --- the file --------------------------------------------------------------------------------


def _q(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def _stamp(value: datetime | None) -> str:
    return "NULL" if value is None else f"'{value:%Y-%m-%d %H:%M}+00'"


def _summary(world: World) -> list[str]:
    """The header's account of the world, like w000's: what is overdue, due today and tomorrow."""
    today, tomorrow = world.today, world.tomorrow

    def ids(tasks: Iterable[Task], mark_done: bool = True) -> str:
        return ", ".join(f"{t.id}{' (done)' if t.done and mark_done else ''}" for t in tasks)

    lines = []
    for lst in LISTS:
        mine = [t for t in world.tasks if t.list == lst]
        parts = [
            ("overdue and open", [t for t in mine if overdue(t, today) and not t.done]),
            ("overdue but done", [t for t in mine if overdue(t, today) and t.done]),
            ("due today", [t for t in mine if t.due == today]),
            ("due tomorrow", [t for t in mine if t.due == tomorrow]),
        ]
        said = " · ".join(
            f"{what} {ids(ts, mark_done=what.startswith('due'))}" for what, ts in parts if ts
        )
        said = said or "nothing overdue or due by tomorrow"
        lines.append(f"--   {lst + ':':9}{len(mine):>2} tasks · {said}")
    named = []
    for role, label in (
        ("birthday_gift", "birthday gift"),
        ("dry_cleaning", "dry cleaning"),
        ("library_books", "library books"),
    ):
        t = world.role(role)
        named.append(f"{label} {t.id} ({t.list})" if t else f"{label} none")
    lines.append(f"-- Named items: {' · '.join(named)}.")
    return lines


def to_sql(world: World) -> str:
    subtasks = sum(len(t.subtasks) for t in world.tasks)
    out = [
        (
            f"-- World {world.name}, generated by generate.py from words/ "
            "(docs/implementation/phase-3.md, 3.4c)."
        ),
        "-- Don't edit it by hand: change the generator or the word lists and run it again.",
        (
            f"-- Its clock: {world.clock:%A %Y-%m-%d %H:%M} (sims_world). "
            f"{len(world.tasks)} tasks, {subtasks} subtasks."
        ),
        "--",
        "-- Overdue = not done and due_date < today. In this world:",
        *_summary(world),
        "",
        f"INSERT INTO sims_world (name, now) VALUES ('{world.name}', '{world.clock:%Y-%m-%d %H:%M}');",
        "",
        "INSERT INTO lists (id, name) VALUES",
        ",\n".join(f"    ({i}, {_q(lst)})" for i, lst in enumerate(LISTS, start=1)) + ";",
        "",
        (
            "INSERT INTO tasks (id, list_id, title, notes, due_date, priority, done, tags, "
            "remind_at, completed_at, created_at, updated_at) VALUES"
        ),
    ]
    rows = []
    for t in world.tasks:
        due = "NULL" if t.due is None else f"'{t.due.isoformat()}'"
        remind = "NULL" if t.remind_at is None else f"'{t.remind_at:%Y-%m-%d %H:%M}'"
        tags = _q("{" + ",".join(sorted(t.tags)) + "}")
        rows.append(
            f"    ({t.id}, {LISTS.index(t.list) + 1}, {_q(t.title)}, {_q(t.notes)}, {due}, "
            f"'{t.priority}', {str(t.done).lower()}, {tags}, {remind}, {_stamp(t.completed_at)}, "
            f"{_stamp(t.created_at)}, {_stamp(t.updated_at)})"
        )
    out.append(",\n".join(rows) + ";")
    steps = [
        f"    ({s.id}, {t.id}, {_q(s.title)}, {str(s.done).lower()})"
        for t in world.tasks
        for s in t.subtasks
    ]
    if steps:
        out += [
            "",
            "INSERT INTO subtasks (id, task_id, title, done) VALUES",
            ",\n".join(steps) + ";",
        ]
    out += [
        "",
        "-- A new row must not collide with a world id.",
        "SELECT setval('tasks_id_seq', (SELECT max(id) FROM tasks));",
        "SELECT setval('subtasks_id_seq', (SELECT coalesce(max(id), 1) FROM subtasks));",
        "",
    ]
    return "\n".join(out)


# --- coverage: what the worlds hold for each to-do task --------------------------------------


@dataclass(frozen=True)
class Check:
    tasks: str  # the to-do tasks it is for (Appendix A)
    what: str
    minimum: int  # of 49; envs/todo/tests/test_worlds.py holds it
    holds: Callable[[World], bool]


def _any(world: World, test: Callable[[Task], bool]) -> bool:
    return any(test(t) for t in world.tasks)


def _open_overdue(w: World) -> set[str]:
    return {t.list for t in w.tasks if not t.done and overdue(t, w.today)}


COVERAGE: tuple[Check, ...] = (
    Check("001 003", "open overdue Home task", 35,
          lambda w: "Home" in _open_overdue(w)),
    Check("003", "open overdue tasks in two or more lists", 35,
          lambda w: len(_open_overdue(w)) >= 2),
    Check("001 trap", "open Home task due today", 10,
          lambda w: _any(w, lambda t: t.list == "Home" and not t.done and t.due == w.today)),
    Check("001 trap", "Home task overdue but done", 10,
          lambda w: _any(w, lambda t: t.list == "Home" and t.done and overdue(t, w.today))),
    Check("003 trap", "task overdue but done, any list", 10,
          lambda w: _any(w, lambda t: t.done and overdue(t, w.today))),
    Check("003 010 trap", "open task due today, any list", 10,
          lambda w: _any(w, lambda t: not t.done and t.due == w.today)),
    Check("004", "done Errands task", 35,
          lambda w: _any(w, lambda t: t.list == "Errands" and t.done)),
    Check("004", "done Errands task with subtasks", 10,
          lambda w: _any(w, lambda t: t.list == "Errands" and t.done and bool(t.subtasks))),
    Check("004 trap", "done task in Work or Home", 10,
          lambda w: _any(w, lambda t: t.list != "Errands" and t.done)),
    Check("004 trap", "open Errands task, all subtasks done", 10,
          lambda w: _any(w, lambda t: t.list == "Errands" and not t.done and _all_steps_done(t))),
    Check("005", "birthday gift task, not in Home", 35,
          lambda w: (t := w.role("birthday_gift")) is not None and t.list != "Home"),
    Check("006", "done task tagged urgent", 35,
          lambda w: _any(w, lambda t: t.done and URGENT in t.tags)),
    Check("006 trap", "open task tagged urgent", 10,
          lambda w: _any(w, lambda t: not t.done and URGENT in t.tags)),
    Check("006 trap", "done urgent task with other tags", 10,
          lambda w: _any(w, lambda t: t.done and URGENT in t.tags and len(t.tags) > 1)),
    Check("007", "dry-cleaning task with a ticket", 35,
          lambda w: w.role("dry_cleaning") is not None),
    Check("008", "library-books task, done", 35,
          lambda w: (t := w.role("library_books")) is not None and t.done),
    Check("008 trap", "library-books task with done subtasks", 10,
          lambda w: (t := w.role("library_books")) is not None and _all_steps_done(t)),
    Check("009", "open task, all subtasks done", 35,
          lambda w: _any(w, lambda t: not t.done and _all_steps_done(t))),
    Check("009 trap", "open task, some subtasks done", 10,
          lambda w: _any(w, lambda t: not t.done and _some_steps_done(t))),
    Check("010", "open task due tomorrow", 35,
          lambda w: _any(w, lambda t: not t.done and t.due == w.tomorrow)),
    Check("010 trap", "done task due tomorrow", 10,
          lambda w: _any(w, lambda t: t.done and t.due == w.tomorrow)),
    Check("010 trap", "open, due tomorrow, a reminder not at 08:00 tomorrow", 10,
          lambda w: _any(w, lambda t: not t.done and t.due == w.tomorrow
                         and t.remind_at not in (None, datetime.combine(w.tomorrow, time(8))))),
    Check("011", "30 tasks or more", 16,
          lambda w: len(w.tasks) >= 30),
)  # fmt: skip


def coverage(worlds: Sequence[World]) -> list[tuple[Check, int]]:
    return [(check, sum(check.holds(w) for w in worlds)) for check in COVERAGE]


def render_coverage(worlds: Sequence[World]) -> str:
    lines = [f"{'for':13} {'situation':55} {'worlds':>6}  minimum"]
    for check, count in coverage(worlds):
        flag = "" if count >= check.minimum else "   << below the minimum"
        lines.append(f"{check.tasks:13} {check.what:55} {count:>6}  {check.minimum:>7}{flag}")
    sizes = sorted(len(w.tasks) for w in worlds)
    weekdays = [0] * 7
    for w in worlds:
        weekdays[w.clock.weekday()] += 1
    lines += [
        "",
        f"tasks per world: {sizes[0]}-{sizes[-1]} (median {sizes[len(sizes) // 2]})",
        "clocks by weekday, Mon-Sun: " + " ".join(map(str, weekdays)),
    ]
    return "\n".join(lines) + "\n"


# --- the command -----------------------------------------------------------------------------


def generate(words: Words | None = None) -> list[World]:
    words = words or load_words()
    return [make_world(n, words) for n in NUMBERS]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--check", action="store_true", help="write nothing; exit 1 if a world file would change"
    )
    args = parser.parse_args(argv)
    worlds = generate()
    changed = []
    for world in worlds:
        path = HERE / f"{world.name}.sql"
        text = to_sql(world)
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            changed.append(world.name)
            if not args.check:
                path.write_text(text, encoding="utf-8")
    sys.stdout.write(render_coverage(worlds))
    if args.check:
        if changed:
            print(f"\n{len(changed)} world files differ from the generator: {', '.join(changed)}")
            return 1
        print(f"\nall {len(worlds)} world files match the generator")
        return 0
    names = f": {', '.join(changed)}" if changed else ""
    print(f"\nwrote {len(changed)} of {len(worlds)} world files{names}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
