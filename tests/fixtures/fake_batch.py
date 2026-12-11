"""Drives a recorded batch with the fake child (fake_run.py), in its own process, for the tests that
signal or kill a batch (tests/test_batch.py).

    python fake_batch.py <home> <batch id> <script> <env>:<stacks> ...

`resume` as the first argument adopts what a killed batch left running, as `foundry batch resume`.
Exits with the batch's exit code.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from foundry import batch, stacks

FAKE_RUN = Path(__file__).with_name("fake_run.py")


def fake_command(home: Path, script: Path) -> batch.CommandFor:
    def command(record: batch.Record, entry: dict[str, Any], stack: stacks.Stack) -> list[str]:
        return [
            sys.executable,
            str(FAKE_RUN),
            "--home",
            str(home),
            "--env",
            entry["env"],
            "--stack",
            stack.name,
            "--attempt-id",
            str(entry["attemptId"]),
            "--n",
            str(entry["n"]),
            "--script",
            str(script),
            *(["--world", str(entry["world"])] if entry.get("world") else []),
            *(["--local"] if entry["local"] else []),
        ]

    return command


def pools_of(specs: list[str]) -> dict[str, list[stacks.Stack]]:
    pools: dict[str, list[stacks.Stack]] = {}
    for spec in specs:
        env, n = spec.split(":")
        pools[env] = [stacks.pool_stack(env, i) for i in range(1, int(n) + 1)]
    return pools


def main(argv: list[str]) -> int:
    adopt = argv[:1] == ["resume"]
    if adopt:
        argv = argv[1:]
    home, batch_id, script = Path(argv[0]), argv[1], Path(argv[2])
    record = batch.Record.load(batch_id, home).lock()
    scheduler = batch.Scheduler(
        record, pools_of(argv[3:]), home=home, command=fake_command(home, script), poll_s=0.05
    )
    if adopt:
        batch.adopt_left_running(scheduler, print)
    code = scheduler.drive()
    batch.end_report(record, home, print)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
