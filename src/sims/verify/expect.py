"""The changes a task expects. Anything that changed and is not listed here fails the run.

A value in Change(...) or Created(...) is compared with ==, unless it is a matcher:
  Text("Call the plumber")   text the model writes (D7): case, runs of spaces and one final full
                             stop don't count, everything else does
  AnyOf(a, b)                any of these values is right (a reminder kept, or moved with its date)
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class Matcher:
    """A value that decides itself whether a column's value is the one expected."""

    def matches(self, actual: Any) -> bool:
        raise NotImplementedError

    def shown(self, show: Callable[[Any], str]) -> str:
        """How a reason prints it; `show` prints a plain value."""
        raise NotImplementedError


class Text(Matcher):
    """Text the model writes, compared after normalising (D7): case, spaces at either end, runs of
    spaces inside, and one full stop at the end don't count. Anything else does.

    Text("Call the plumber") matches "call the plumber", "Call  the plumber." and " Call the plumber ",
    not "Call plumber", "Call the plumber!" or "Call the plumber..".
    """

    def __init__(self, text: str) -> None:
        if not isinstance(text, str) or not normal(text):
            raise ValueError(f"Text needs some text, not {text!r}")
        self.text = text

    def matches(self, actual: Any) -> bool:
        return isinstance(actual, str) and normal(actual) == normal(self.text)

    def shown(self, show: Callable[[Any], str]) -> str:
        return f"{show(self.text)} (case, spaces and a final full stop aside)"

    def __repr__(self) -> str:
        return f"Text({self.text!r})"


class AnyOf(Matcher):
    """Any of these values is right. AnyOf(seeded, moved): a reminder may stay or move with its date.

    The values may be matchers themselves.
    """

    def __init__(self, *values: Any) -> None:
        if not values:
            raise ValueError("AnyOf needs at least one value")
        self.values = values

    def matches(self, actual: Any) -> bool:
        return any(same(actual, v) for v in self.values)

    def shown(self, show: Callable[[Any], str]) -> str:
        if len(self.values) == 1:
            return show(self.values[0])
        return (
            "one of "
            + ", ".join(show(v) for v in self.values[:-1])
            + f" or {show(self.values[-1])}"
        )

    def __repr__(self) -> str:
        return "AnyOf(" + ", ".join(repr(v) for v in self.values) + ")"


def normal(text: str) -> str:
    """D7's normal form: spaces collapsed and trimmed, one final full stop dropped, case folded."""
    text = " ".join(text.split())
    if text.endswith("."):
        text = text[:-1].rstrip()
    return text.casefold()


def same(actual: Any, expected: Any) -> bool:
    """Whether a column's value is what a Change or Created asks for."""
    if isinstance(expected, Matcher):
        return expected.matches(actual)
    return actual == expected


class Change:
    """Row `key` of `table` must end with these column values, and no other column may change.

    Change("tasks", 5, done=True)
    """

    def __init__(self, table: str, key: Any, **values: Any) -> None:
        if not values:
            raise ValueError("Change needs at least one column value")
        self.table, self.key, self.values = table, key, values

    def __repr__(self) -> str:
        cols = ", ".join(f"{k}={v!r}" for k, v in self.values.items())
        return f"Change({self.table!r}, {self.key!r}, {cols})"


class Created:
    """A new row must exist in `table` whose columns include these values.

    Created("tasks", title="Buy milk", list_id=3)
    """

    def __init__(self, table: str, **values: Any) -> None:
        if not values:
            raise ValueError("Created needs at least one column value to recognise the row")
        self.table, self.values = table, values

    def __repr__(self) -> str:
        cols = ", ".join(f"{k}={v!r}" for k, v in self.values.items())
        return f"Created({self.table!r}, {cols})"


class Deleted:
    """Row `key` of `table` must be gone.

    Deleted("tasks", 7)
    """

    def __init__(self, table: str, key: Any) -> None:
        self.table, self.key = table, key

    def __repr__(self) -> str:
        return f"Deleted({self.table!r}, {self.key!r})"


Expected = Change | Created | Deleted
