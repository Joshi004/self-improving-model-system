"""The changes a task expects. Anything that changed and is not listed here fails the run."""

from __future__ import annotations

from typing import Any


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
