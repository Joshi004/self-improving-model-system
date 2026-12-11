"""Reading a batch: pass rates, the attempt list, and the sample for hand review (phase 3.3).

    uv run foundry report <batch|latest> [--json] [--color WHEN]
    uv run foundry report <batch|latest> --list [--label L] [--task T] [--model M]
    uv run foundry sample <batch|latest> [-n 20] [--fail N] [--seed S] [--force]

Everything here is read from batches/<batch>/batch.json and the runs/<attempt>/attempt.json of each
attempt it names, never from other attempts in runs/, and nothing is written except review.md.

How an attempt counts:
- PASS and FAIL are results: the rate is PASS out of PASS + FAIL, shown as a count (4/5).
- INFRA never counts in the rate: our env, runner or setup failed, or the task was edited during the
  attempt. An entry that left no attempt.json ("lost") counts as INFRA.
- A retried attempt and its retry are both kept, each with its own label.
- Entries not done yet (pending, or running in a batch still going) are in no row.

A task that ran under more than one version (task hash) in a batch gets one row per version, never
added together, and a warning.

The sample picks attempts for hand review (3.8): FAILs up to a share, every task at least once, the
rest PASSes, spread over tasks and models. The same batch and seed give the same picks. It writes
batches/<batch>/review.md, and never over one that exists (it may hold the owner's verdicts).
"""

from __future__ import annotations

import fnmatch
import json
import random
import secrets
import shlex
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from foundry import batch
from foundry.show import Style
from foundry.task import ROOT

REVIEW_FILE = "review.md"
# D14's recommendation: about 6 FAIL in 20
FAIL_SHARE = 0.3
DEFAULT_SAMPLE = 20


class ReportError(RuntimeError):
    """A batch that cannot be read, or a sample that cannot be written."""


# --- the attempts ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attempt:
    """One done entry of a batch, with its attempt.json (None when it wrote none: lost)."""

    entry: dict[str, Any]
    summary: dict[str, Any] | None

    @property
    def n(self) -> int:
        return int(self.entry["n"])

    @property
    def task(self) -> str:
        return str(self.entry["task"])

    @property
    def model(self) -> str:
        # the entry's name for it, as asked; attempt.json's "model" is the harness's catalogue model
        return str(self.entry["model"])

    @property
    def world(self) -> str:
        """The world it ran on: attempt.json's, else the one its entry was given, else `-` (an
        attempt from before 3.4c, or one that never started)."""
        return str((self.summary or {}).get("world") or self.entry.get("world") or "-")

    @property
    def id(self) -> str | None:
        return self.entry.get("attemptId")

    @property
    def lost(self) -> bool:
        return self.summary is None and self.entry.get("label") is None

    @property
    def label(self) -> str:
        """PASS, FAIL or INFRA: attempt.json's label, else the entry's; lost counts as INFRA."""
        found = (self.summary or {}).get("label") or self.entry.get("label")
        return found if found in batch.LABELS else "INFRA"

    @property
    def shown_label(self) -> str:
        return "LOST" if self.lost else self.label

    @property
    def task_hash(self) -> str | None:
        return (self.summary or {}).get("taskHash")

    @property
    def reasons(self) -> list[str]:
        """FAIL: the verifier's reasons; INFRA: why it is not usable; PASS: none."""
        if self.lost:
            return [str(self.entry.get("error") or "lost: the attempt wrote no attempt.json")]
        summary = self.summary or {}
        if self.label == "FAIL":
            return [str(r) for r in ((summary.get("verdict") or {}).get("reasons") or [])]
        if self.label == "INFRA":
            return [str(r) for r in summary.get("reasons") or []] or ["no reason recorded"]
        return []

    @property
    def seconds(self) -> float | None:
        took = (self.summary or {}).get("durationMs")
        return took / 1000 if isinstance(took, int | float) else None

    @property
    def tokens(self) -> int | None:
        """Prompt + completion tokens over the attempt's model requests; None when not recorded."""
        usage = ((self.summary or {}).get("modelUsage") or {}).get("usage") or {}
        parts = [usage.get("prompt"), usage.get("completion")]
        if all(p is None for p in parts):
            return None
        return sum(int(p) for p in parts if isinstance(p, int | float))

    @property
    def tool_calls(self) -> int | None:
        calls = (self.summary or {}).get("toolCalls")
        return calls if isinstance(calls, int) else None


def attempts(record: batch.Record, runs: Path) -> list[Attempt]:
    """The batch's done entries, in entry order, each with its attempt.json."""
    return [
        Attempt(e, batch.read_summary(runs, e.get("attemptId")))
        for e in record.entries
        if e.get("state") == "done"
    ]


def load(ref: str, home: Path = ROOT) -> tuple[batch.Record, list[Attempt]]:
    try:
        record = batch.Record.load(ref, home)
    except batch.BatchError as err:
        raise ReportError(str(err)) from err
    return record, attempts(record, home / batch.RUNS)


# --- the report -----------------------------------------------------------------------------------


def build(record: batch.Record, done: list[Attempt]) -> dict[str, Any]:
    """The report as data: `--json` prints it, `render` turns it into text."""
    data = record.data
    started_with = {t["id"]: t.get("hash") for t in data.get("tasks") or []}
    task_order = [t["id"] for t in data.get("tasks") or []]
    model_order = [m["name"] for m in data.get("models") or []]

    # the versions each task ran under, in the order they first appear
    versions: dict[str, list[str | None]] = defaultdict(list)
    for a in done:
        version = a.task_hash or started_with.get(a.task)
        if version not in versions[a.task]:
            versions[a.task].append(version)

    groups: dict[tuple[str, str, str | None], list[Attempt]] = defaultdict(list)
    for a in done:
        groups[(a.task, a.model, a.task_hash or started_with.get(a.task))].append(a)

    def order(key: tuple[str, str, str | None]) -> tuple[int, str, int, str, int]:
        task, model, version = key
        return (
            _index(task_order, task),
            task,
            _index(model_order, model),
            model,
            versions[task].index(version),
        )

    rows = [
        _row(task, model, version, groups[(task, model, version)], split=len(versions[task]) > 1)
        for task, model, version in sorted(groups, key=order)
    ]

    by_model: dict[str, list[Attempt]] = defaultdict(list)
    for a in done:
        by_model[a.model].append(a)
    models = [
        {"model": m, **_counts(by_model[m])}
        for m in sorted(by_model, key=lambda m: (_index(model_order, m), m))
    ]

    left = [e for e in record.entries if e.get("state") != "done"]
    tokens = [t for t in (a.tokens for a in done) if t is not None]
    return {
        "batch": {
            "id": record.id,
            "command": data.get("command"),
            "createdAt": data.get("createdAt"),
            "endedAt": data.get("endedAt"),
            "resumedAt": data.get("resumedAt") or [],
            "stopped": data.get("stopped"),
            "record": str(record.path),
        },
        "rows": rows,
        "models": models,
        "totals": {
            "attempts": len(done),
            **_counts(done),
            "lost": sum(1 for a in done if a.lost),
            "retried": sum(1 for e in record.entries if e.get("retried")),
            "tokens": sum(tokens),
            "notRunYet": len(left),
        },
        "warnings": _warnings(record, done, versions, started_with),
    }


def _index(order: list[str], item: str) -> int:
    return order.index(item) if item in order else len(order)


def _counts(group: Iterable[Attempt]) -> dict[str, Any]:
    labels = Counter(a.label for a in group)
    passed, failed = labels["PASS"], labels["FAIL"]
    return {
        "pass": passed,
        "fail": failed,
        "infra": labels["INFRA"],
        "rate": f"{passed}/{passed + failed}" if passed + failed else "-",
    }


def _median(values: Iterable[float | None]) -> float | None:
    found = [v for v in values if v is not None]
    return statistics.median(found) if found else None


def _row(
    task: str, model: str, version: str | None, group: list[Attempt], *, split: bool
) -> dict[str, Any]:
    # medians over results only: an INFRA attempt was cut short, or judged by a changed task
    results = [a for a in group if a.label in ("PASS", "FAIL")]
    return {
        "task": task,
        "model": model,
        "taskHash": version,
        # true when the task ran under more than one version in this batch: one row per version
        "split": split,
        **_counts(group),
        "medianSeconds": _median(a.seconds for a in results),
        "medianTokens": _median(a.tokens for a in results),
        "medianToolCalls": _median(a.tool_calls for a in results),
        "failReasons": _tally(a.reasons for a in group if a.label == "FAIL"),
        "infraReasons": _tally(a.reasons for a in group if a.label == "INFRA"),
        "attempts": [a.id for a in group],
    }


def _tally(reason_lists: Iterable[list[str]]) -> list[dict[str, Any]]:
    """Reasons grouped by exact text, most frequent first, each counted once per attempt."""
    counts: Counter[str] = Counter()
    for reasons in reason_lists:
        counts.update(list(dict.fromkeys(reasons)))
    return [{"reason": r, "count": c} for r, c in counts.most_common()]


def _warnings(
    record: batch.Record,
    done: list[Attempt],
    versions: dict[str, list[str | None]],
    started_with: dict[str, str | None],
) -> list[str]:
    warnings: list[str] = []
    for task, seen in versions.items():
        if len(seen) > 1 or seen[0] != started_with.get(task):
            counts = Counter(
                a.task_hash or started_with.get(a.task) for a in done if a.task == task
            )
            parts = ", ".join(
                f"{_short(v)}{' (at the start)' if v == started_with.get(task) else ''} ×{counts[v]}"
                for v in seen
            )
            warnings.append(
                f"{task} was edited during the batch: it ran as {parts}; rows are per version"
            )
    sims, harness = record.data.get("sims") or {}, record.data.get("harness") or {}
    warnings += batch.provenance_warnings(sims, harness)
    other = [
        a
        for a in done
        if a.summary is not None
        and (
            _pin(a.summary.get("sims")) != _pin(sims)
            or _pin(a.summary.get("harness")) != _pin(harness)
        )
    ]
    if other:
        named = ", ".join(f"#{a.n}" for a in other[:5]) + (" …" if len(other) > 5 else "")
        warnings.append(
            f"{_plural(len(other), 'attempt')} ran on other code than the batch recorded ({named}): "
            "local models run on the code on disk"
        )
    return warnings


def _pin(pin: Any) -> tuple[Any, Any]:
    pin = pin or {}
    return pin.get("commit"), pin.get("dirty")


def _short(digest: str | None) -> str:
    return digest.removeprefix("sha256:")[:12] if digest else "unknown"


# --- as text --------------------------------------------------------------------------------------


def k_tokens(n: float | None) -> str:
    """7300 → 7.3K; 1500000 → 1.5M."""
    if n is None:
        return "-"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1000:
        return f"{n / 1000:.1f}K"
    return f"{n:.0f}"


def _secs(s: float | None) -> str:
    return "-" if s is None else f"{s:.1f}"


def _number(v: float | None) -> str:
    return "-" if v is None else f"{v:g}"


def _when(stamp: str | None) -> str:
    return stamp.replace("T", " ").rstrip("Z")[:19] + " UTC" if stamp else "-"


def _span(start: str | None, end: str | None) -> str | None:
    try:
        a, b = (datetime.fromisoformat(s) for s in (start, end))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    total = int((b - a).total_seconds())
    return f"{total // 60} min {total % 60} s" if total >= 60 else f"{total} s"


def render(report: dict[str, Any], *, color: bool = False, width: int = 100) -> str:
    s = Style(color)
    b = report["batch"]
    out = [s.bold(f"batch {b['id']}")]
    if b.get("command"):
        out.append(s.dim(f"  {b['command']}"))
    took = _span(b.get("createdAt"), b.get("endedAt"))
    out.append(
        f"  started {_when(b.get('createdAt'))}"
        + (f", ended {_when(b.get('endedAt'))[11:]} ({took})" if took else ", not ended")
        + (f", resumed {len(b['resumedAt'])}×" if b.get("resumedAt") else "")
    )
    out.append("")

    rows = report["rows"]
    if not rows:
        out.append("no attempt has finished yet")
    else:
        names = [r["task"] + (f" @{_short(r['taskHash'])}" if r["split"] else "") for r in rows]
        tw = max(len("task"), *(len(n) for n in names))
        mw = max(len("model"), *(len(r["model"]) for r in rows), len("by model"))
        head = (
            f"{'task':<{tw}}  {'model':<{mw}}  PASS FAIL INFRA   rate  median s  median tokens"
            "  tool calls"
        )
        out.append(s.bold(head))
        for name, r in zip(names, rows, strict=True):
            out.append(
                f"{name:<{tw}}  {r['model']:<{mw}}  {_counted(r, s)}  "
                f"{_secs(r['medianSeconds']):>8}  {k_tokens(r['medianTokens']):>13}  "
                f"{_number(r['medianToolCalls']):>10}"
            )
            for kind, key, paint in (
                ("FAIL", "failReasons", s.bad),
                ("INFRA", "infraReasons", s.warn),
            ):
                for item in r[key]:
                    tag = f"{kind} ×{item['count']}"
                    text = _cut(item["reason"], width - tw - 12)
                    out.append(f"{'':<{tw}}  {paint(f'{tag:<9}')} {s.dim(text)}")
        out.append("")
        for m in report["models"]:
            out.append(f"{'by model':<{tw}}  {m['model']:<{mw}}  {_counted(m, s)}")

    t = report["totals"]
    out.append("")
    out.append(
        f"total: {t['attempts']} attempts: {t['pass']} PASS, {t['fail']} FAIL, {t['infra']} INFRA"
        + (f" ({t['lost']} lost)" if t["lost"] else "")
        + (f"; {t['retried']} retried" if t["retried"] else "")
        + f"; {k_tokens(t['tokens'])} tokens"
    )
    if b.get("stopped"):
        out.append(s.warn(f"  stopped: {b['stopped']}"))
    if t["notRunYet"]:
        out.append(s.warn(f"  {t['notRunYet']} not run yet: uv run foundry batch resume {b['id']}"))
    for warning in report["warnings"]:
        out.append(s.warn(f"! {warning}"))
    out.append(s.dim(f"  record: {_where(b['record'])}"))
    return "\n".join(out) + "\n"


def _counted(r: dict[str, Any], s: Style) -> str:
    infra = f"{r['infra']:>5}"
    return f"{r['pass']:>4} {r['fail']:>4} {s.warn(infra) if r['infra'] else infra}  {r['rate']:>5}"


def _cut(text: str, room: int) -> str:
    room = max(room, 40)
    return text if len(text) <= room else text[: room - 1] + "…"


def _where(path: str) -> str:
    try:
        return str(Path(path).relative_to(ROOT))
    except ValueError:
        return path


# --- the list -------------------------------------------------------------------------------------


def select(
    done: list[Attempt],
    *,
    label: str | None = None,
    task: str | None = None,
    model: str | None = None,
) -> list[Attempt]:
    """Filters combine; `task` takes a pattern (todo/*); INFRA includes lost attempts."""
    return [
        a
        for a in done
        if (label is None or a.label == label.upper())
        and (task is None or fnmatch.fnmatchcase(a.task, task))
        and (model is None or a.model == model)
    ]


def render_list(chosen: list[Attempt], *, color: bool = False) -> str:
    s = Style(color)
    if not chosen:
        return "no attempts match\n"
    nw = len(str(max(a.n for a in chosen)))
    tw = max(len(a.task) for a in chosen)
    mw = max(len(a.model) for a in chosen)
    ww = max(len(a.world) for a in chosen)
    out = []
    for a in chosen:
        secs = f"{a.seconds:.1f} s" if a.seconds is not None else "-"
        note = ""
        if a.entry.get("retryOf"):
            note = f"  (retry of #{a.entry['retryOf']})"
        elif a.entry.get("retried"):
            note = "  (retried)"
        shown = a.shown_label
        out.append(
            f"#{a.n:<{nw}}  {a.task:<{tw}}  {a.model:<{mw}}  {a.world:<{ww}}  {s.label(f'{shown:<5}') if shown != 'LOST' else s.warn(shown)}"
            f"  {secs:>8}  {a.entry.get('stack') or '-'}  {a.id or '-'}{s.dim(note)}"
        )
    out.append(s.dim("open one: uv run foundry show <attempt id> [--thinking]"))
    return "\n".join(out) + "\n"


# --- the sample -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Sample:
    picks: list[Attempt]
    seed: int
    n: int
    fail: int
    notes: list[str]


def pick(
    done: list[Attempt],
    n: int = DEFAULT_SAMPLE,
    *,
    fail: int | None = None,
    seed: int | None = None,
    task_order: list[str] | None = None,
) -> Sample:
    """FAILs up to `fail` (default 30 % of n), every task at least once, the rest PASSes; each
    step spread over tasks (and models), at random from `seed`. INFRA is never picked."""
    if n < 1:
        raise ReportError("-n must be 1 or more")
    fail = round(n * FAIL_SHARE) if fail is None else fail
    if not 0 <= fail <= n:
        raise ReportError(f"--fail must be between 0 and n ({n})")
    seed = secrets.randbelow(1_000_000) if seed is None else seed
    rng = random.Random(seed)
    pool = [a for a in done if a.label in ("PASS", "FAIL") and a.id]
    tasks = sorted({a.task for a in pool}, key=lambda t: (_index(task_order or [], t), t))
    notes: list[str] = []
    picked: list[Attempt] = []

    def free(label: str, task: str | None = None) -> list[Attempt]:
        return [
            a
            for a in pool
            if a.label == label and a not in picked and (task is None or a.task == task)
        ]

    # 1. FAILs, spread over tasks
    picked += _spread(free("FAIL"), fail, lambda a: a.task, rng)
    # 2. every task at least once: a PASS, or a FAIL when it has none
    uncovered = [t for t in tasks if all(a.task != t for a in picked)]
    room = n - len(picked)
    if len(uncovered) > room:
        notes.append(f"{len(tasks)} tasks but n is {n}: not covered: {', '.join(uncovered[room:])}")
    for task in uncovered[:room]:
        options = free("PASS", task) or free("FAIL", task)
        picked.append(rng.choice(options))
    # 3. the rest PASSes, spread over task × model; 4. FAILs when PASSes run out
    picked += _spread(free("PASS"), n - len(picked), lambda a: (a.task, a.model), rng)
    picked += _spread(free("FAIL"), n - len(picked), lambda a: (a.task, a.model), rng)

    fails = sum(1 for a in picked if a.label == "FAIL")
    if fails < fail:
        found = f"only {_plural(fails, 'FAIL attempt')}" if fails else "no FAIL attempt"
        notes.append(f"{found} to pick, asked for {fail}")
    elif fails > fail:
        notes.append(f"too few PASS attempts: {fails} FAIL picked, asked for {fail}")
    if len(picked) < n:
        notes.append(f"only {len(picked)} PASS or FAIL attempts in the batch, asked for {n}")
    picked.sort(key=lambda a: (_index(task_order or [], a.task), a.task, a.n))
    return Sample(picks=picked, seed=seed, n=n, fail=fail, notes=notes)


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _spread(
    candidates: list[Attempt], k: int, key: Callable[[Attempt], Any], rng: random.Random
) -> list[Attempt]:
    """Up to k candidates, one from each group in turn (groups and members in random order)."""
    if k <= 0:
        return []
    groups: dict[Any, list[Attempt]] = defaultdict(list)
    for a in candidates:
        groups[key(a)].append(a)
    keys = sorted(groups, key=str)
    rng.shuffle(keys)
    for g in keys:
        rng.shuffle(groups[g])
    chosen: list[Attempt] = []
    while len(chosen) < k and any(groups[g] for g in keys):
        for g in keys:
            if groups[g] and len(chosen) < k:
                chosen.append(groups[g].pop())
    return chosen


CHECKLIST = """\
- **PASS:** was it right for the right reasons? Not by luck, and not by a guess that the verifier
  cannot tell apart from a right answer.
- **FAIL:** was it really wrong? Or is the verifier too strict, or the prompt ambiguous?
- **As training data:** would you want the student to copy this trajectory as it is? Look for needless
  calls, odd retries, thinking that wanders, and claims the student could not make.
- **The harness:** anything off in `tool_search`, summaries, nudges, the date stamp or the platform
  line.
"""


def review_markdown(record: batch.Record, sample: Sample, *, today: str | None = None) -> str:
    today = today or datetime.now(UTC).strftime("%Y-%m-%d")
    labels = Counter(a.label for a in sample.picks)
    command = shlex.join(
        [
            "uv", "run", "foundry", "sample", record.id,
            "-n", str(sample.n), "--fail", str(sample.fail), "--seed", str(sample.seed),
        ]
    )  # fmt: skip
    lines = [
        f"# Hand review: batch {record.id}",
        "",
        f"- **Batch:** `{record.id}`"
        + (f" (`{record.data['command']}`)" if record.data.get("command") else ""),
        f"- **Picked on {today} by:** `{command}` (the same command picks the same attempts)",
        (
            f"- **Picks:** {len(sample.picks)}: {labels['PASS']} PASS, {labels['FAIL']} FAIL, "
            f"over {_plural(len({a.task for a in sample.picks}), 'task')} and "
            f"{_plural(len({a.model for a in sample.picks}), 'model')}"
        ),
        "- **Open one:** `uv run foundry show <attempt> --thinking`",
        (
            "- **Verdict:** good, bad or unsure, and a note. Fill yours in first; Claude adds its "
            "own notes after you, in the last column."
        ),
    ]
    lines += [f"- **Note:** {note}" for note in sample.notes]
    lines += ["", "## Checklist", "", CHECKLIST.rstrip(), "", "## Attempts", ""]
    lines.append(
        "| # | attempt | task | model | world | label | your verdict | your note | Claude's note |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for i, a in enumerate(sample.picks, 1):
        lines.append(f"| {i} | `{a.id}` | {a.task} | {a.model} | {a.world} | {a.label} |  |  |  |")
    return "\n".join(lines) + "\n"


def write_sample(
    ref: str,
    n: int = DEFAULT_SAMPLE,
    *,
    fail: int | None = None,
    seed: int | None = None,
    force: bool = False,
    home: Path = ROOT,
) -> tuple[Path, Sample]:
    record, done = load(ref, home)
    target = record.folder / REVIEW_FILE
    if target.exists() and not force:
        raise ReportError(
            f"{_where(str(target))} exists and may hold your verdicts: not written again "
            "(--force writes it anew)"
        )
    sample = pick(
        done, n, fail=fail, seed=seed, task_order=[t["id"] for t in record.data.get("tasks") or []]
    )
    if not sample.picks:
        raise ReportError(f"batch {record.id} has no PASS or FAIL attempt to review")
    target.write_text(review_markdown(record, sample), encoding="utf-8")
    return target, sample


def report_json(report: dict[str, Any]) -> str:
    return json.dumps(report, indent=2) + "\n"
