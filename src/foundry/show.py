"""The terminal reader: one attempt's trajectory (src/foundry/trajectory.py) as text.

    uv run foundry show <attempt id | latest | path> [--raw] [--thinking] [--setup] [--color WHEN]

In order: a header, the setup before the first model request, the prompt as the model saw it,
numbered steps, the end of the run, the final answer, and the verdict with the label. `--raw`
prints, under each part, the log lines it was built from, exactly as they are in the file. Without
colour the text has no escape codes, so it reads the same in a pipe or a file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from foundry.events import line_data
from foundry.task import ROOT
from foundry.trajectory import ModelTurn, Note, Step, ToolStep, Trajectory

INDENT = "    "


@dataclass(frozen=True)
class Style:
    color: bool

    def _wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.color and text else text

    def bold(self, text: str) -> str:
        return self._wrap("1", text)

    def dim(self, text: str) -> str:
        return self._wrap("2", text)

    def cyan(self, text: str) -> str:
        return self._wrap("36", text)

    def magenta(self, text: str) -> str:
        return self._wrap("35", text)

    def label(self, label: Any) -> str:
        code = {"PASS": "1;32", "FAIL": "1;31", "INFRA": "1;33"}.get(str(label), "1")
        return self._wrap(code, str(label))

    def warn(self, text: str) -> str:
        return self._wrap("33", text)

    def bad(self, text: str) -> str:
        return self._wrap("31", text)


def render(
    traj: Trajectory,
    *,
    raw: bool = False,
    thinking: bool = False,
    setup: bool = False,
    color: bool = False,
) -> str:
    out = _Out(traj, Style(color), raw)
    out.header()
    out.setup(full=setup)
    out.prompt()
    out.steps(thinking=thinking)
    out.end()
    out.final_answer()
    out.verdict()
    return "\n".join(out.lines) + "\n"


class _Out:
    def __init__(self, traj: Trajectory, style: Style, raw: bool) -> None:
        self.traj = traj
        self.s = style
        self.raw = raw
        self.lines: list[str] = []

    # --- helpers ------------------------------------------------------------------------------

    def say(self, text: str = "") -> None:
        self.lines.append(text)

    def heading(self, title: str) -> None:
        self.say()
        self.say(self.s.bold(title))

    def field(self, name: str, value: str) -> None:
        pad = f"{name:<10}"
        first, *rest = value.split("\n") if value else [""]
        self.say(f"{INDENT}{self.s.dim(pad)}{first}")
        for line in rest:
            self.say(f"{INDENT}{' ' * len(pad)}{line}" if line else "")

    def block(self, text: str, indent: str = INDENT) -> None:
        for line in text.split("\n"):
            self.say(f"{indent}{line}" if line else "")

    def raw_lines(self, seqs: list[int]) -> None:
        if not self.raw:
            return
        for seq in seqs:
            text = self.traj.raw.get(seq)
            if text is not None:
                self.say(f"{INDENT}{self.s.dim('raw')} {self.s.dim(text)}")

    # --- sections -----------------------------------------------------------------------------

    def header(self) -> None:
        sm = self.traj.summary
        self.say(
            f"{self.s.bold('Attempt ' + str(sm.get('attemptId')))}   {self.s.label(sm.get('label'))}"
        )
        self.field("task", f"{sm.get('task')}  {self.s.dim(_short(sm.get('taskHash')))}")
        self.field("model", _model_line(sm))
        world = sm.get("world")
        if isinstance(world, str):  # since 3.4b
            self.field("world", world)
        clock = sm.get("clock") or {}
        # since 3.4b the world's time as well; older runs were stamped at 10:00
        when = str(clock.get("now")).replace("T", " ") if clock.get("now") else clock.get("today")
        self.field("date", f"{when} ({clock.get('source')})" if clock else "not read")
        self.field("harness", _commit_line(sm.get("harness"), self.s))
        self.field("sims", _commit_line(sm.get("sims"), self.s))
        image = sm.get("image")
        self.field("image", image if image else "none (the runner ran on the host)")
        stack = sm.get("stack")
        if isinstance(stack, dict):  # since 3.1
            self.field("stack", _stack_line(stack, sm.get("envHash"), self.s))
        batch = sm.get("batch")
        if isinstance(batch, dict):  # since 3.2
            self.field("batch", f"{batch.get('id')}  #{batch.get('n')}")
        took = sm.get("durationMs")
        took_text = f", took {took / 1000:.1f} s" if isinstance(took, int) else ""
        self.field("started", f"{sm.get('startedAt')}{took_text}")
        problems = self.traj.problems
        if problems:
            listed = "\n".join(f"- {p}" for p in problems)
            self.field(
                "log", self.s.warn(f"{len(problems)} problem(s) against the schema\n{listed}")
            )
        else:
            self.field("log", f"{_where(self.traj.path)}, {len(self.traj.events)} lines, valid")
        self.raw_lines(self.traj.sections["header"])

    def setup(self, *, full: bool) -> None:
        t = self.traj
        self.heading("Setup")
        before = t.first("control", "health", when="before")
        reset = t.first("control", "reset")
        env = _health(line_data(before)) if before else "not checked"
        if reset:
            env += f"; reset {'ok' if line_data(reset).get('ok') else 'failed'}"
        self.field("env", env)
        self.field("runner", self._runner_line())
        setup_mcp = [
            line_data(e)
            for e in t.events
            if e["seq"] in t.sections["setup"] and e.get("source") == "mcp"
        ]
        if setup_mcp:
            self.field("mcp", _exchanges(setup_mcp))
        tools = line_data(t.first("runner", "tools"))
        rendered = tools.get("rendered") if isinstance(tools.get("rendered"), list) else []
        if tools:
            names = ", ".join(str(r.get("name")) for r in rendered if isinstance(r, dict))
            more = "" if full else self.s.dim("  (--setup for the definitions)")
            self.field(
                "tools",
                f"{len(rendered)} offered, {_short(tools.get('hash'))}{more}\n{names}",
            )
        stamp = line_data(t.first("harness", "context")).get("context")
        if isinstance(stamp, dict) and stamp.get("time"):
            self.field("stamp", str(stamp["time"]))
        if t.system_prompt is not None:
            first = t.system_prompt.strip().split("\n", 1)[0]
            more = "" if full else self.s.dim("  (--setup for the full text)")
            self.field("system", f"{len(t.system_prompt)} chars: {first}{more}")
        if full and t.system_prompt is not None:
            self.say()
            self.say(f"{INDENT}{self.s.bold('System prompt')}")
            self.block(t.system_prompt, INDENT * 2)
        if full and rendered:
            self.say()
            self.say(f"{INDENT}{self.s.bold('Tool definitions')}")
            self.block(json.dumps(rendered, indent=2, ensure_ascii=False), INDENT * 2)
        self.raw_lines(t.sections["setup"])

    def _runner_line(self) -> str:
        t = self.traj
        start = t.first("control", "runner-start")
        if start is None:
            return "not started"
        d = line_data(start)
        if d.get("how") == "container":
            text = f"container {d.get('container')}"
            proxy = d.get("proxy")
            if isinstance(proxy, dict):
                text += f", model proxy {proxy.get('container')}"
        else:
            text = f"{d.get('how')} (node on this machine)"
        text += f", timeout {_seconds(d.get('timeoutS'))}"
        started = line_data(t.first("runner", "start"))
        if started:
            text += (
                f"\nnode {started.get('node')}, {started.get('platform')}/{started.get('arch')}, "
                f"spec v{started.get('spec')}"
            )
        return text

    def prompt(self) -> None:
        t = self.traj
        if t.prompt_seen is not None:
            self.heading("Prompt (as the model saw it)")
            self.block(t.prompt_seen)
        else:
            self.heading("Prompt (never sent: the model was not called)")
            self.block(str(t.summary.get("filledPrompt") or t.summary.get("prompt")))

    def steps(self, *, thinking: bool) -> None:
        self.heading("Steps")
        if not self.traj.steps:
            self.say(f"{INDENT}none")
        for number, step in enumerate(self.traj.steps, start=1):
            self.say()
            if isinstance(step, ModelTurn):
                self._turn(number, step, thinking)
            elif isinstance(step, ToolStep):
                self._tool(number, step)
            else:
                self._note(number, step)
            self.raw_lines(step.seqs)

    def _title(self, number: int, step: Step, what: str) -> None:
        sources = []
        for seq in step.seqs:
            source = str(self.traj.line(seq).get("source"))
            if source not in sources:
                sources.append(source)
        when = self.s.dim(_clock(step.t))
        self.say(f"{self.s.bold(f'[{number}]')} {when}  {what}  {self.s.dim('·'.join(sources))}")

    def _turn(self, number: int, turn: ModelTurn, thinking: bool) -> None:
        self._title(number, turn, f"{self.s.cyan('model turn')} (round {turn.round})")
        tokens = _turn_tokens(turn)
        if tokens:
            self.field("tokens", tokens)
        for attempt in turn.tries:
            if attempt.get("error"):
                self.field("error", self.s.bad(f"try {attempt.get('try')}: {attempt['error']}"))
        if turn.thinking.strip():
            if thinking:
                self.field("thinking", self.s.dim(turn.thinking.strip()))
            else:
                hidden = f"({len(turn.thinking.strip())} chars; --thinking to show)"
                self.field("thinking", self.s.dim(hidden))
        if turn.text.strip():
            self.field("says", turn.text.strip())
        if turn.calls:
            self.field("calls", ", ".join(turn.calls))
        if not (turn.text.strip() or turn.calls or turn.tries or turn.sent):
            self.field("answer", self.s.warn("none recorded (the run stopped during this turn)"))

    def _tool(self, number: int, step: ToolStep) -> None:
        args = json.dumps(step.args, ensure_ascii=False) if step.args is not None else ""
        self._title(number, step, f"{self.s.magenta('tool')} {step.name} {args}".rstrip())
        if step.approval is not None:
            a = step.approval
            call = a.get("call") if isinstance(a.get("call"), dict) else {}
            decision = {True: "yes", False: "no"}.get(a.get("decision"), str(a.get("decision")))
            intent = call.get("intent")
            text = f"{decision}, by {a.get('by')}"
            if intent:
                text += f': "{intent}"'
            self.field("approval", text)
        elif step.decision:
            self.field("approval", f"none asked ({step.decision}, effect {step.effect})")
        if step.exchanges:
            self.field("mcp", _exchanges(step.exchanges))
        if step.has_result:
            self.field("result", _result(step.result))
            for name, value in step.result_extra.items():
                self.field(name, _pretty(value))
        else:
            self.field("result", self.s.warn("none recorded"))

    def _note(self, number: int, note: Note) -> None:
        paint = {"error": self.s.bad, "summary": self.s.cyan}.get(note.kind, self.s.warn)
        self._title(number, note, paint(note.title))
        if note.body:
            self.block(note.body)

    def end(self) -> None:
        t = self.traj
        self.heading("End")
        metrics = line_data(t.first("harness", "metrics"))
        if metrics:
            rounds = metrics.get("rounds") if isinstance(metrics.get("rounds"), list) else []
            self.field(
                "run",
                f"{metrics.get('outcome') or 'no outcome'}, stop {metrics.get('stopReason')}, "
                f"{len(rounds)} rounds, {metrics.get('durationMs')} ms "
                f"(model {metrics.get('modelMs')}, tools {metrics.get('toolMs')})",
            )
        exit_line = t.first("control", "runner-exit")
        if exit_line is not None:
            d = line_data(exit_line)
            code = d.get("exitCode")
            text = f"exit {code}" if code is not None else "no exit code"
            text += f" after {d.get('durationMs')} ms"
            if d.get("reason"):
                text = self.s.bad(f"{d['reason']} ({text})")
            if d.get("cutOff"):
                text += self.s.warn("; its last line was cut off")
            self.field("runner", text)
        report = line_data(t.first("runner", "report"))
        if report:
            self.field("report", _report(report, self.s))
        elif exit_line is not None:
            self.field("report", self.s.warn("none written"))
        after = t.first("control", "health", when="after")
        if after:
            self.field("env", _health(line_data(after)))
        self.raw_lines(t.sections["end"])

    def final_answer(self) -> None:
        self.heading("Final answer")
        if self.traj.final_answer is not None:
            self.block(self.traj.final_answer)
        else:
            self.say(f"{INDENT}{self.s.warn('none: ' + str(self.traj.no_answer))}")

    def verdict(self) -> None:
        t = self.traj
        self.heading("Verdict")
        verify = t.first("control", "verify")
        verdict = line_data(verify).get("verdict") if verify else None
        if isinstance(verdict, dict):
            self.field("passed", "yes" if verdict.get("passed") else "no")
            self.field("reasons", _listed(verdict.get("reasons")))
            self.field("warnings", _listed(verdict.get("warnings")))
            details = verdict.get("details")
            changes = details.get("changes") if isinstance(details, dict) else None
            if isinstance(changes, list):
                self.field("changes", _changes(changes))
        else:
            self.field("verify", "not run")
        label = line_data(t.first("control", "label"))
        self.field("label", self.s.label(label.get("label")))
        if label.get("reasons"):
            self.block("\n".join(f"- {r}" for r in label["reasons"]), INDENT + " " * 10)
        self.raw_lines(t.sections["verdict"])


# --- formatting ---------------------------------------------------------------------------------


def _where(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def _short(digest: Any) -> str:
    text = str(digest or "")
    algo, _, hexed = text.partition(":")
    return f"{algo}:{hexed[:12]}" if hexed else text


def _clock(t: str) -> str:
    # 2026-12-09T12:55:06.628Z -> 12:55:06.628
    return t[11:23] if len(t) >= 23 else t


def _seconds(value: Any) -> str:
    return f"{value:g} s" if isinstance(value, (int, float)) else str(value)


def _model_line(sm: dict[str, Any]) -> str:
    choice = sm.get("modelChoice") or {}
    remote = sm.get("remote")
    source = f" (chosen by {choice.get('source')})" if choice.get("source") else ""
    if isinstance(remote, dict):
        return (
            f"{choice.get('name')}: remote {remote.get('remoteId')}, shaped for {sm.get('model')}, "
            f"window {remote.get('ctxSize')}{source}"
        )
    return f"{choice.get('name')}: local {sm.get('model')}{source}"


def _stack_line(stack: dict[str, Any], env_hash: Any, s: Style) -> str:
    """`todo-s2 (env code current)`: the stack's recorded env hash against the env code on disk then."""
    name = str(stack.get("name")) + (" (the env's own)" if stack.get("own") else "")
    running = stack.get("envHash")
    if not running:
        code = s.dim("env code unknown")
    elif running == env_hash:
        code = "env code current"
    else:
        code = s.warn(f"env code stale: started from {_short(running)}")
    return f"{name}  {code}"


def _commit_line(pin: Any, s: Style) -> str:
    if not isinstance(pin, dict):
        return "not recorded"
    commit = str(pin.get("commit") or "")[:12]
    notes = []
    if pin.get("dirty"):
        notes.append(s.warn("local changes"))
    pinned = pin.get("pinned")
    if pinned and pinned != pin.get("commit"):
        notes.append(s.warn(f"off the pin {str(pinned)[:12]}"))
    elif pinned:
        notes.append("at the pin")
    return f"{commit} ({', '.join(notes)})" if notes else commit


def _health(d: dict[str, Any]) -> str:
    services = d.get("services")
    listed = (
        ", ".join(f"{k} {v}" for k, v in services.items()) if isinstance(services, dict) else ""
    )
    state = "healthy" if d.get("ok") else "unhealthy"
    return f"{state} {d.get('when')} ({listed})" if listed else f"{state} {d.get('when')}"


def _exchanges(exchanges: list[dict[str, Any]]) -> str:
    parts = []
    total = 0
    for x in exchanges:
        response = x.get("response") if isinstance(x.get("response"), dict) else {}
        status = response.get("status", "error" if x.get("error") else "?")
        parts.append(f"{x.get('method')} {status}")
        total += x.get("ms") or 0
    return f"{' · '.join(parts)} ({total} ms)"


def _turn_tokens(turn: ModelTurn) -> str:
    if turn.tries:
        last = turn.tries[-1]
        response = last.get("response") if isinstance(last.get("response"), dict) else {}
        usage = response.get("usage") if isinstance(response.get("usage"), dict) else {}
        text = (
            f"{usage.get('prompt')} in, {usage.get('completion')} out "
            f"({usage.get('reasoning')} reasoning), {usage.get('cached')} cached, {last.get('ms')} ms"
        )
        if response.get("finishReason"):
            text += f", finish {response['finishReason']}"
        if len(turn.tries) > 1:
            text += f", {len(turn.tries)} tries"
        return text
    if turn.sent:
        tokens = turn.sent.get("tokens") if isinstance(turn.sent.get("tokens"), dict) else {}
        ttft = tokens.get("timeToFirstToken")
        ttft_text = f", first token {ttft:.0f} ms" if isinstance(ttft, (int, float)) else ""
        text = (
            f"{tokens.get('prompt')} in, {tokens.get('generated')} out, "
            f"{tokens.get('cached')} cached{ttft_text}, {turn.sent.get('outcome')}"
        )
        if turn.sent.get("reason"):
            text += f": {turn.sent['reason']}"
        return text
    return ""


def _pretty(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) if not isinstance(value, str) else value


def _result(result: Any) -> str:
    """An MCP result `{status, body, ...}` shows its status, its body pretty-printed, then each other
    field the harness added for the model (such as `hookContext`) on its own line; anything else as
    JSON."""
    if not (isinstance(result, dict) and "body" in result):
        return _pretty(result)
    body = result["body"]
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            pass
    lines = [f"status {result['status']}"] if "status" in result else []
    lines.append(_pretty(body))
    lines += [f"{k}: {_pretty(v)}" for k, v in result.items() if k not in ("status", "body")]
    return "\n".join(lines)


def _report(report: dict[str, Any], s: Style) -> str:
    reasons = report.get("infraReasons") or []
    parts = [s.bad(f"infra: {'; '.join(map(str, reasons))}") if reasons else "no infra reasons"]
    parts.append(f"{report.get('toolCalls', 0)} tool calls")
    model = report.get("modelReport")
    if isinstance(model, dict):
        usage = model.get("usage") if isinstance(model.get("usage"), dict) else {}
        parts.append(
            f"{model.get('requests')} model requests, {usage.get('prompt')} in, "
            f"{usage.get('completion')} out"
        )
        if model.get("budgetHit"):
            parts.append(s.warn(f"budget hit: {model['budgetHit']}"))
    return ", ".join(parts)


def _listed(items: Any) -> str:
    if not items:
        return "none"
    return "\n".join(f"- {item}" for item in items)


def _changes(changes: list[Any]) -> str:
    if not changes:
        return "none"
    lines = []
    for change in changes:
        if not isinstance(change, dict):
            lines.append(f"- {change}")
            continue
        columns = change.get("columns")
        cols = ""
        if isinstance(columns, dict):
            cols = ", ".join(
                f"{name} {json.dumps(v[0])} → {json.dumps(v[1])}"
                if isinstance(v, list) and len(v) == 2
                else f"{name} {json.dumps(v)}"
                for name, v in columns.items()
            )
        lines.append(f"- {change.get('table')} {change.get('key')} {change.get('kind')}: {cols}")
    return "\n".join(lines)
