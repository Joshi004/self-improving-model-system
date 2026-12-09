"""One attempt's event log as a trajectory: the steps a person reads, built from the log and nothing else.

The terminal reader (`foundry show`, src/foundry/show.py) prints it. The HTML reader and Phase 3's hand
review are meant to reuse it.

Every line of the log is claimed by exactly one part of the trajectory, so nothing in the log is left
out without a trace:
    header   attempt-start, today
    setup    what happened before the model's first request: health before, reset, runner-start, the
             runner's start, the MCP setup exchanges, the tools offered, run-started, context
    steps    model turns (an inference-call and the model lines after it), tool calls (every line
             with the call's callId), summaries (fold), errors, and `other`: any line no rule knows
    end      runner-exit, health after, metrics, the runner's report
    verdict  verify, label

Model lines are grouped by position, not by their `round` field: an inference-call opens a turn, and
the thinking, content, model requests and inference-sent after it belong to that turn until the next
one. (A local run can report round 4 for the text that follows the inference-call of round 5.)
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from foundry.events import (
    EVENTS_FILE,
    Event,
    LogError,
    line_data,
    line_key,
    read_events,
    summary,
    validate,
)
from foundry.task import ROOT

RUNS = ROOT / "runs"

SECTIONS = ("header", "setup", "end", "verdict")

_SECTION_OF: dict[tuple[str, str], str] = {
    ("control", "attempt-start"): "header",
    ("control", "today"): "header",
    ("control", "reset"): "setup",
    ("control", "runner-start"): "setup",
    ("runner", "start"): "setup",
    ("runner", "tools"): "setup",
    ("harness", "run-started"): "setup",
    ("harness", "context"): "setup",
    ("control", "runner-exit"): "end",
    ("harness", "metrics"): "end",
    ("runner", "report"): "end",
    ("control", "verify"): "verdict",
    ("control", "label"): "verdict",
}

# the lines of a model turn, after the inference-call that opens it
_TURN_LINES = {
    ("harness", "thinking"),
    ("harness", "content"),
    ("harness", "inference-sent"),
    ("model", "request"),
}

# the lines of a tool call, matched by callId
_TOOL_LINES = {
    ("runner", "approval"),
    ("harness", "tool-call"),
    ("harness", "tool-activity"),
    ("harness", "tool-result"),
    ("mcp", "exchange"),
}

# the fields of a tool-result line that are not the result itself
_RESULT_PLACE = {"name", "result", "runId", "round", "callId", "agent"}


class ShowError(ValueError):
    """The attempt cannot be found, or its log cannot be read."""


@dataclass
class ModelTurn:
    t: str
    round: Any
    seqs: list[int]
    thinking: str = ""
    text: str = ""
    # the tools this turn asked for, in order
    calls: list[str] = field(default_factory=list)
    # remote: the model request lines (response, usage, error), one per try
    tries: list[dict[str, Any]] = field(default_factory=list)
    # local: the inference-sent line (tokens, outcome)
    sent: dict[str, Any] | None = None


@dataclass
class ToolStep:
    t: str
    call_id: str | None
    seqs: list[int]
    name: str | None = None
    args: Any = None
    effect: str | None = None
    # the runner's approval line: call, decision, by
    approval: dict[str, Any] | None = None
    # the harness's tool-activity decision (auto, allowed, ...)
    decision: str | None = None
    exchanges: list[dict[str, Any]] = field(default_factory=list)
    has_result: bool = False
    result: Any = None
    # tool-result fields beyond the result, such as an untrimmed copy
    result_extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Note:
    # summary (fold), error, or other
    kind: str
    t: str
    seqs: list[int]
    title: str
    body: str = ""


Step = ModelTurn | ToolStep | Note


@dataclass
class Trajectory:
    path: Path
    events: list[Event]
    # seq -> the line exactly as it is in the file
    raw: dict[int, str]
    problems: list[str]
    # attempt.json's fields, so the reader and the summary say the same things
    summary: dict[str, Any]
    sections: dict[str, list[int]]
    steps: list[Step]
    system_prompt: str | None
    # the user message of the first request, date stamp included; None when no request was made
    prompt_seen: str | None
    final_answer: str | None
    # why there is no final answer, when there is none
    no_answer: str | None

    def line(self, seq: int) -> Event:
        return self.events[self._index[seq]]

    def __post_init__(self) -> None:
        self._index = {e["seq"]: i for i, e in enumerate(self.events)}

    def first(self, source: str, kind: str, **match: Any) -> Event | None:
        """The first line of this source and kind whose data has the given values."""
        for event in self.events:
            if line_key(event) != (source, kind):
                continue
            data = line_data(event)
            if all(data.get(k) == v for k, v in match.items()):
                return event
        return None


def resolve(attempt: str, runs: Path = RUNS) -> Path:
    """The events.jsonl of `latest`, an attempt id under runs/, or a folder or file path."""
    if attempt == "latest":
        found = (
            sorted(d for d in runs.iterdir() if (d / EVENTS_FILE).is_file())
            if runs.is_dir()
            else []
        )
        if not found:
            raise ShowError(f"no attempt with an {EVENTS_FILE} in {runs}")
        return found[-1] / EVENTS_FILE
    given = Path(attempt)
    for path in (given, runs / attempt):
        if path.is_file():
            return path
        if path.is_dir():
            if not (path / EVENTS_FILE).is_file():
                raise ShowError(
                    f"{path} has no {EVENTS_FILE}: attempts record one since sub-phase 2.3"
                )
            return path / EVENTS_FILE
    raise ShowError(f"no attempt {attempt!r} in {runs}")


def load(attempt: str, runs: Path = RUNS) -> Trajectory:
    path = resolve(attempt, runs)
    try:
        events = read_events(path)
    except (OSError, LogError) as err:
        raise ShowError(str(err)) from err
    if not events:
        raise ShowError(f"{path} is empty")
    return build(path, events)


def build(path: Path, events: list[Event]) -> Trajectory:
    raw: dict[int, str] = {}
    for text in path.read_text(encoding="utf-8").splitlines():
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict) and isinstance(line.get("seq"), int):
            raw[line["seq"]] = text

    sections: dict[str, list[int]] = {name: [] for name in SECTIONS}
    steps: list[Step] = []
    tools: dict[str, ToolStep] = {}
    turn: ModelTurn | None = None
    system_prompt: str | None = None
    prompt_seen: str | None = None

    for event in events:
        seq, t, data = event["seq"], str(event.get("t", "")), line_data(event)
        key = line_key(event)
        section = _section(key, data)
        if section:
            sections[section].append(seq)
            continue

        if key == ("harness", "inference-call"):
            call = data.get("call") if isinstance(data.get("call"), dict) else {}
            turn = ModelTurn(t=t, round=call.get("round"), seqs=[seq])
            steps.append(turn)
            if prompt_seen is None:
                system_prompt = _message(call, "system")
                prompt_seen = _message(call, "user")
            continue

        if key in _TURN_LINES and turn is not None:
            turn.seqs.append(seq)
            if key == ("harness", "thinking"):
                turn.thinking += str(data.get("text", ""))
            elif key == ("harness", "content"):
                turn.text += str(data.get("text", ""))
            elif key == ("model", "request"):
                turn.tries.append(data)
            else:
                turn.sent = data
            continue

        if key in _TOOL_LINES:
            call_id = _call_id(key, data)
            if call_id is not None:
                step = tools.get(call_id)
                if step is None:
                    step = tools[call_id] = ToolStep(t=t, call_id=call_id, seqs=[])
                    steps.append(step)
                step.seqs.append(seq)
                _fill_tool(step, key, data)
                if key == ("harness", "tool-call") and turn is not None:
                    turn.calls.append(str(data.get("name")))
                continue

        steps.append(_note(seq, t, key, data))

    final, why = _final_answer(steps, events)
    return Trajectory(
        path=path,
        events=events,
        raw=raw,
        problems=validate(path),
        summary=summary(events),
        sections=sections,
        steps=steps,
        system_prompt=system_prompt,
        prompt_seen=prompt_seen,
        final_answer=final,
        no_answer=why,
    )


def _section(key: tuple[Any, Any], data: dict[str, Any]) -> str | None:
    if key == ("control", "health"):
        return {"before": "setup", "after": "end"}.get(data.get("when"))
    if key == ("mcp", "exchange") and data.get("phase") == "setup":
        return "setup"
    return _SECTION_OF.get(key)


def _message(call: dict[str, Any], role: str) -> str | None:
    for message in call.get("messages") or []:
        if isinstance(message, dict) and message.get("role") == role:
            content = message.get("content")
            return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return None


def _call_id(key: tuple[Any, Any], data: dict[str, Any]) -> str | None:
    if key == ("runner", "approval"):
        call = data.get("call")
        found = call.get("callId") if isinstance(call, dict) else None
    else:
        found = data.get("callId")
    return found if isinstance(found, str) and found else None


def _fill_tool(step: ToolStep, key: tuple[Any, Any], data: dict[str, Any]) -> None:
    if key == ("runner", "approval"):
        step.approval = data
        call = data.get("call") if isinstance(data.get("call"), dict) else {}
        step.name = step.name or call.get("name")
        if step.args is None:
            step.args = call.get("arguments")
    elif key == ("harness", "tool-call"):
        step.name = data.get("name")
        step.args = data.get("args")
        step.effect = data.get("effect")
    elif key == ("harness", "tool-activity"):
        step.decision = data.get("decision")
    elif key == ("mcp", "exchange"):
        step.exchanges.append(data)
    else:
        step.name = step.name or data.get("name")
        step.has_result = True
        step.result = data.get("result")
        step.result_extra = {k: v for k, v in data.items() if k not in _RESULT_PLACE}


def _note(seq: int, t: str, key: tuple[Any, Any], data: dict[str, Any]) -> Note:
    source, kind = key
    if key == ("harness", "fold"):
        if data.get("phase") == "done":
            title = f"older turns folded into a summary ({data.get('foldedTurns')} turns)"
            return Note("summary", t, [seq], title, str(data.get("summary", "")))
        return Note("summary", t, [seq], "folding older turns")
    if key == ("harness", "error"):
        name = data.get("name") or data.get("code") or "error"
        return Note("error", t, [seq], f"harness error: {name}", str(data.get("message", "")))
    if key == ("harness", "aborted"):
        return Note("error", t, [seq], "harness: the run was aborted")
    if key == ("runner", "error"):
        stage = data.get("stage")
        title = f"runner error ({stage})" if stage else "runner error"
        return Note("error", t, [seq], title, str(data.get("message", data.get("error", ""))))
    preview = json.dumps(data, ensure_ascii=False)
    if len(preview) > 200:
        preview = preview[:200] + "…"
    return Note("other", t, [seq], f"{source}/{kind}", preview)


def _final_answer(steps: list[Step], events: list[Event]) -> tuple[str | None, str | None]:
    turns = [s for s in steps if isinstance(s, ModelTurn)]
    exit_data = next(
        (line_data(e) for e in events if line_key(e) == ("control", "runner-exit")), None
    )
    stopped = exit_data.get("reason") if exit_data else None
    if turns and not turns[-1].calls and turns[-1].text.strip():
        return turns[-1].text.strip(), None
    if not turns:
        if exit_data is None:
            return None, "the runner was not started"
        return None, stopped or "the model was never called"
    if stopped:
        return None, stopped
    metrics = next((line_data(e) for e in events if line_key(e) == ("harness", "metrics")), {})
    if turns[-1].calls:
        outcome = metrics.get("outcome")
        return None, f"the last turn called a tool and the run ended ({outcome or 'no outcome'})"
    return None, "the last turn has no text"
