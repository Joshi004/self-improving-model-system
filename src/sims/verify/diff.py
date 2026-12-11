"""Compare a world's current state with its seed: every table, every column.

Pure functions over plain data, so they can be tested without a database:
    tables = {"tasks": {5: {"id": 5, "done": False, ...}, ...}, "lists": {...}}
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from .expect import Matcher

Rows = Mapping[Any, Mapping[str, Any]]  # primary key -> row
Tables = Mapping[str, Rows]  # table name -> rows


@dataclass(frozen=True)
class Diff:
    """One row that is not as it was seeded."""

    table: str
    key: Any
    kind: str  # "created", "deleted" or "changed"
    columns: dict[str, tuple[Any, Any]] = field(default_factory=dict)  # column -> (before, after)
    label: str = ""  # a readable name for the row, e.g. its title

    def describe(self, only: Iterable[str] | None = None) -> str:
        name = f"{self.table} {self.key}" + (f" ({self.label})" if self.label else "")
        if self.kind == "created":
            return f"{name} was created"
        if self.kind == "deleted":
            return f"{name} was deleted"
        columns = [c for c in self.columns if only is None or c in set(only)]
        changes = ", ".join(
            f"{c} changed {show(self.columns[c][0])} -> {show(self.columns[c][1])}" for c in columns
        )
        return f"{name}: {changes}"

    def plain(self) -> dict[str, Any]:
        """JSON-ready form, for a verdict's details."""
        return {
            "table": self.table,
            "key": plain(self.key),
            "kind": self.kind,
            "columns": {c: [plain(b), plain(a)] for c, (b, a) in self.columns.items()},
        }


def diff_world(
    seed: Tables,
    now: Tables,
    skip_tables: Iterable[str] = (),
    skip_columns: Iterable[str] = (),
) -> list[Diff]:
    """Every difference between `seed` and `now`, in table and key order.

    skip_tables: table names not compared at all (e.g. an activity log).
    skip_columns: "table.column" names not compared (e.g. timestamps the backend sets).
    """
    skipped_tables = set(skip_tables)
    skipped_columns = set(skip_columns)
    diffs: list[Diff] = []
    for table in sorted(set(seed) | set(now)):
        if table in skipped_tables:
            continue
        before_rows, after_rows = seed.get(table, {}), now.get(table, {})
        for key in sorted(set(before_rows) | set(after_rows), key=_sort_key):
            before, after = before_rows.get(key), after_rows.get(key)
            if before is None:
                diffs.append(Diff(table, key, "created", label=label(after)))
            elif after is None:
                diffs.append(Diff(table, key, "deleted", label=label(before)))
            else:
                changed = {
                    column: (before.get(column), after.get(column))
                    for column in sorted(set(before) | set(after))
                    if f"{table}.{column}" not in skipped_columns
                    and before.get(column) != after.get(column)
                }
                if changed:
                    diffs.append(Diff(table, key, "changed", changed, label(before)))
    return diffs


def label(row: Mapping[str, Any] | None) -> str:
    """A readable name for a row: its title or name, if it has one."""
    for column in ("title", "name", "subject", "email"):
        if row and row.get(column):
            return repr(row[column])
    return ""


def show(value: Any) -> str:
    """A value as a person reads it in a reason."""
    if isinstance(value, Matcher):
        return value.shown(show)
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, str):
        return repr(value)
    if isinstance(value, datetime):  # before date, which it subclasses
        whole_minute = not (value.second or value.microsecond)
        return value.isoformat(sep=" ", timespec="minutes" if whole_minute else "auto")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(show(v) for v in value) + "]"
    return str(value)


def plain(value: Any) -> Any:
    """A value as JSON can carry it."""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


def _sort_key(key: Any) -> tuple[str, Any]:
    # keys of one table share a type, but sort safely if they don't
    return (type(key).__name__, key)
