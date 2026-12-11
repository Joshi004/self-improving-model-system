"""The shared verifier logic: a task says what should change, this fails everything else.

A task's verifier is `verify(world) -> Verdict` and must end with `return world.check(...)`;
the control service refuses any other result. So no verifier can skip the side-effect check.

`evaluate()` holds the rules and works on plain data (unit-tested without a database).
`World` reads the data from Postgres: the seed snapshot (schema `sims_seed`, taken by the
control service at every reset), the live tables (schema `public`), and the foreign keys that
delete child rows with their parent (ON DELETE CASCADE), so an expected Deleted(parent) covers them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .diff import Diff, Tables, _sort_key, diff_world, label, plain, show
from .expect import Change, Created, Deleted, Expected, same

# (child table, foreign-key column, parent table): child rows go when their parent row is deleted
Cascade = tuple[str, str, str]

SEED_SCHEMA = "sims_seed"
_SEAL = object()  # marks a Verdict made by check(), so the control service can tell


@dataclass
class Evaluation:
    missing: list[str] = field(default_factory=list)  # expected changes that did not happen
    unexpected: list[str] = field(default_factory=list)  # changes nobody asked for
    setup: list[str] = field(default_factory=list)  # mistakes in the task's own expectations
    warnings: list[str] = field(default_factory=list)  # touched rows that ended unchanged
    diffs: list[Diff] = field(default_factory=list)


@dataclass
class Verdict:
    passed: bool
    reasons: list[str]
    warnings: list[str]
    details: dict[str, Any]
    seal: object = field(default=None, repr=False, compare=False)


def is_checked(result: object) -> bool:
    """True only for a Verdict returned by World.check()."""
    return isinstance(result, Verdict) and result.seal is _SEAL


def evaluate(
    seed: Tables,
    now: Tables,
    expected: Sequence[Expected],
    skip_tables: Iterable[str] = (),
    skip_columns: Iterable[str] = (),
    touched: Iterable[tuple[str, Any]] = (),
    cascades: Iterable[Cascade] = (),
) -> Evaluation:
    """Match the expected changes against everything that changed.

    touched: (table, key) pairs some write went to (from the activity log), for warnings.
    cascades: (child, fk column, parent) foreign keys that delete child rows with their parent.
      A deleted child row whose parent row was deleted too went with it: an expected
      Deleted(parent) covers it, and an unexpected one names it in the parent's reason.
    """
    skipped_tables, skipped_columns = set(skip_tables), set(skip_columns)
    out = Evaluation(diffs=diff_world(seed, now, skipped_tables, skipped_columns))
    by_row = {(d.table, d.key): d for d in out.diffs}
    covered: set[tuple[str, Any]] = set()  # rows an expectation accounts for
    went_with = _went_with(seed, by_row, cascades)  # deleted parent -> the deleted rows under it

    def not_compared(table: str, columns: Iterable[str]) -> list[str]:
        if table in skipped_tables:
            return [table]
        return [f"{table}.{c}" for c in columns if f"{table}.{c}" in skipped_columns]

    for exp in expected:
        if isinstance(exp, Change):
            seed_row = seed.get(exp.table, {}).get(exp.key)
            hidden = not_compared(exp.table, exp.values)
            if hidden:
                out.setup.append(f"setup error: {exp!r} names what is not compared: {hidden}")
                continue
            if seed_row is None:
                out.setup.append(f"setup error: {exp!r}: no such row in the seed")
                continue
            if all(same(seed_row.get(c), v) for c, v in exp.values.items()):
                out.setup.append(f"setup error: {exp!r} is already true in the seed")
                continue
            covered.add((exp.table, exp.key))
            name = f"{exp.table} {exp.key}" + (f" ({label(seed_row)})" if label(seed_row) else "")
            diff = by_row.get((exp.table, exp.key))
            if diff is not None and diff.kind == "deleted":
                out.missing.append(
                    f"missing: {name} should end with {_values(exp.values)}, but it was deleted"
                )
                continue
            now_row = now.get(exp.table, {}).get(exp.key, {})
            for column, value in exp.values.items():
                if not same(now_row.get(column), value):
                    out.missing.append(
                        f"missing: {name}: {column} should be {show(value)}, "
                        f"is {show(now_row.get(column))}"
                    )
            extra = [c for c in (diff.columns if diff else {}) if c not in exp.values]
            if extra:
                out.unexpected.append(f"unexpected: {diff.describe(only=extra)}")

        elif isinstance(exp, Deleted):
            seed_row = seed.get(exp.table, {}).get(exp.key)
            if exp.table in skipped_tables:
                out.setup.append(f"setup error: {exp!r}: table {exp.table} is not compared")
                continue
            if seed_row is None:
                out.setup.append(f"setup error: {exp!r}: no such row in the seed")
                continue
            diff = by_row.get((exp.table, exp.key))
            if diff is not None and diff.kind == "deleted":
                covered.add((exp.table, exp.key))
                covered.update(went_with.get((exp.table, exp.key), ()))
            else:
                name = f"{exp.table} {exp.key}" + (
                    f" ({label(seed_row)})" if label(seed_row) else ""
                )
                out.missing.append(f"missing: {name} should be deleted, but it still exists")

        elif isinstance(exp, Created):
            hidden = not_compared(exp.table, exp.values)
            if hidden:
                out.setup.append(f"setup error: {exp!r} names what is not compared: {hidden}")
                continue
            rows = now.get(exp.table, {})
            match = next(
                (
                    d
                    for d in out.diffs
                    if d.table == exp.table
                    and d.kind == "created"
                    and (d.table, d.key) not in covered
                    and all(same(rows[d.key].get(c), v) for c, v in exp.values.items())
                ),
                None,
            )
            if match is None:
                out.missing.append(f"missing: no new {exp.table} row with {_values(exp.values)}")
            else:
                covered.add((match.table, match.key))

        else:
            raise TypeError(f"not an expected change: {exp!r} (use Change, Created or Deleted)")

    under_a_parent = {row for rows in went_with.values() for row in rows}
    for diff in out.diffs:
        row = (diff.table, diff.key)
        if row in covered or row in under_a_parent:
            continue  # a row that went with its parent is named in the parent's reason
        reason = f"unexpected: {diff.describe()}"
        children = [r for r in went_with.get(row, ()) if r not in covered]
        if children:
            reason += ", and with it " + "; ".join(
                f"{table} " + ", ".join(str(key) for key in keys)
                for table, keys in _by_table(children)
            )
        out.unexpected.append(reason)

    for table, key in sorted(set(touched), key=lambda tk: (tk[0], str(tk[1]))):
        if (table, key) in covered or (table, key) in by_row:
            continue  # expected, or already reported as a change
        row = seed.get(table, {}).get(key)
        name = f"{table} {key}" + (f" ({label(row)})" if label(row) else "")
        out.warnings.append(f"{name} was changed and changed back: it ends as seeded")

    return out


def _values(values: Mapping[str, Any]) -> str:
    return ", ".join(f"{c}={show(v)}" for c, v in values.items())


def _went_with(
    seed: Tables, by_row: Mapping[tuple[str, Any], Diff], cascades: Iterable[Cascade]
) -> dict[tuple[str, Any], list[tuple[str, Any]]]:
    """Each deleted row's deleted descendants, through the cascades, at any depth.

    A child row counts as gone with its parent when both are deleted: the end state can't tell a
    cascade from deleting the child first, and both mean the same.
    """
    parents: dict[str, list[tuple[str, str]]] = {}
    for child, column, parent in cascades:
        parents.setdefault(child, []).append((column, parent))

    def deleted(row: tuple[str, Any]) -> bool:
        diff = by_row.get(row)
        return diff is not None and diff.kind == "deleted"

    def deleted_parent(row: tuple[str, Any]) -> tuple[str, Any] | None:
        seed_row = seed.get(row[0], {}).get(row[1]) or {}
        for column, parent in parents.get(row[0], ()):
            candidate = (parent, seed_row.get(column))
            if deleted(candidate):
                return candidate
        return None

    out: dict[tuple[str, Any], list[tuple[str, Any]]] = {}
    for row in sorted((r for r in by_row if deleted(r)), key=lambda r: (r[0], *_sort_key(r[1]))):
        seen = {row}
        parent = deleted_parent(row)
        while parent is not None and parent not in seen:  # every ancestor it went with
            out.setdefault(parent, []).append(row)
            seen.add(parent)
            parent = deleted_parent(parent)
    return out


def _by_table(rows: Iterable[tuple[str, Any]]) -> list[tuple[str, list[Any]]]:
    grouped: dict[str, list[Any]] = {}
    for table, key in rows:
        grouped.setdefault(table, []).append(key)
    return sorted(grouped.items())


# --- reading the world from Postgres -----------------------------------------------------


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def public_tables(conn: Any) -> list[str]:
    rows = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
    ).fetchall()
    return [_first(r) for r in rows]


def primary_key(conn: Any, table: str) -> str:
    """The single primary-key column of public.<table>; anything else is an error."""
    rows = conn.execute(
        "SELECT a.attname FROM pg_index i "
        "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = %s::regclass AND i.indisprimary",
        (f"public.{_ident(table)}",),
    ).fetchall()
    if len(rows) != 1:
        raise ValueError(
            f"table {table} needs a single-column primary key to be compared "
            f"(found {len(rows)} key columns); or list it in skip_tables"
        )
    return _first(rows[0])


def has_snapshot(conn: Any) -> bool:
    row = conn.execute(
        "SELECT count(*) FROM information_schema.schemata WHERE schema_name = %s", (SEED_SCHEMA,)
    ).fetchone()
    return bool(_first(row))


def cascades(conn: Any) -> list[Cascade]:
    """The single-column foreign keys between public tables that delete with the parent."""
    rows = conn.execute(
        "SELECT child.relname AS child, a.attname AS fk_column, parent.relname AS parent "
        "FROM pg_constraint c "
        "JOIN pg_class child ON child.oid = c.conrelid "
        "JOIN pg_class parent ON parent.oid = c.confrelid "
        "JOIN pg_namespace n ON n.oid = child.relnamespace "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1] "
        "WHERE c.contype = 'f' AND c.confdeltype = 'c' AND n.nspname = 'public' "
        "AND cardinality(c.conkey) = 1 "
        "ORDER BY 1, 2"
    ).fetchall()
    return [(r["child"], r["fk_column"], r["parent"]) for r in rows]


def take_snapshot(conn: Any, skip_tables: Iterable[str] = ()) -> list[str]:
    """Copy every public table into schema sims_seed. Call right after seeding, same transaction."""
    skipped = set(skip_tables)
    tables = public_tables(conn)
    for table in tables:
        if table not in skipped:
            primary_key(conn, table)  # fail now, not at verify time
    conn.execute(f"DROP SCHEMA IF EXISTS {SEED_SCHEMA} CASCADE")
    conn.execute(f"CREATE SCHEMA {SEED_SCHEMA}")
    for table in tables:
        conn.execute(f"CREATE TABLE {SEED_SCHEMA}.{_ident(table)} AS TABLE public.{_ident(table)}")
    return tables


def _first(row: Any) -> Any:
    return next(iter(row.values())) if isinstance(row, Mapping) else row[0]


class World:
    """What a verifier sees: the seed, the current state, the world's clock, and check().

    conn must be a read-only psycopg connection with dict rows (the control service makes it).
    clock is the loaded world's local date and time (its sims_world row): `world.clock`, and its
    date as `world.today`. config is the environment's verify.toml.
    """

    def __init__(self, conn: Any, clock: datetime, config: Mapping[str, Any] | None = None) -> None:
        self.conn, self.clock, self.today = conn, clock, clock.date()
        config = config or {}
        compare = config.get("compare", {})
        self.skip_tables: list[str] = list(compare.get("skip_tables", []))
        self.skip_columns: list[str] = list(compare.get("skip_columns", []))
        self.activity: Mapping[str, str] | None = config.get("activity")
        self._tables = [t for t in public_tables(conn) if t not in self.skip_tables]
        self._cache: dict[tuple[str, str], dict[Any, dict[str, Any]]] = {}

    def seed(self, table: str) -> dict[Any, dict[str, Any]]:
        """public.<table> as it was seeded: {primary key: row}."""
        return self._rows(SEED_SCHEMA, table)

    def now(self, table: str) -> dict[Any, dict[str, Any]]:
        """public.<table> as it is now: {primary key: row}."""
        return self._rows("public", table)

    def _rows(self, schema: str, table: str) -> dict[Any, dict[str, Any]]:
        if (schema, table) not in self._cache:
            key = primary_key(self.conn, table)
            rows = self.conn.execute(f"SELECT * FROM {schema}.{_ident(table)}").fetchall()
            self._cache[(schema, table)] = {r[key]: dict(r) for r in rows}
        return self._cache[(schema, table)]

    def touched(self) -> list[tuple[str, Any]]:
        """Rows some write went to, from the env's activity log (if it declares one).

        verify.toml's [activity] names the log `table` and its `row_column`, and either a
        `table_column` (each row names the table it wrote) or a fixed `row_table` (one table).
        """
        if not self.activity:
            return []
        a = self.activity
        log, row = _ident(a["table"]), _ident(a["row_column"])
        if "table_column" in a:
            rows = self.conn.execute(
                f"SELECT DISTINCT {_ident(a['table_column'])} AS t, {row} AS k FROM public.{log}"
            ).fetchall()
            return [(r["t"], r["k"]) for r in rows]
        rows = self.conn.execute(f"SELECT DISTINCT {row} AS k FROM public.{log}").fetchall()
        return [(a["row_table"], r["k"]) for r in rows]

    def check(
        self,
        expected: Sequence[Expected],
        reasons: Sequence[str] = (),
        details: Mapping[str, Any] | None = None,
    ) -> Verdict:
        """PASS only if the task's own reasons are empty and exactly `expected` changed."""
        seed = {t: self.seed(t) for t in self._tables}
        now = {t: self.now(t) for t in self._tables}
        ev = evaluate(
            seed,
            now,
            expected,
            self.skip_tables,
            self.skip_columns,
            self.touched(),
            cascades(self.conn),
        )
        all_reasons = [*reasons, *ev.setup, *ev.missing, *ev.unexpected]
        return Verdict(
            passed=not all_reasons,
            reasons=all_reasons,
            warnings=ev.warnings,
            details={
                "today": self.today.isoformat(),
                "clock": self.clock.isoformat(),
                **{k: _plain_deep(v) for k, v in (details or {}).items()},
                "expected": [repr(e) for e in expected],
                "changes": [d.plain() for d in ev.diffs],
            },
            seal=_SEAL,
        )


def _plain_deep(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(k): _plain_deep(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_plain_deep(v) for v in value]
    return plain(value)
