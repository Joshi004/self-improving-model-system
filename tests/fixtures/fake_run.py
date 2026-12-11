"""A stand-in for `foundry run` in batch tests (tests/test_batch.py): no Docker, no model.

    python fake_run.py --home H --env E --stack S --attempt-id ID --n N --script FILE [--world W]

Like `foundry run`, it holds the stack's lock for the whole attempt (exit 4 when the stack is busy),
writes runs/<id>/attempt.json (with its world, as a real run records it) and exits 0 PASS, 2 FAIL
or 3 INFRA; SIGTERM ends it as INFRA, as Ctrl-C does a real run. What it does is scripted per batch entry in FILE (JSON):
    {"<n>": {"exit": 0|1|2|3|4, "sleep": seconds, "ignore_term": bool, "once": bool}}
`once`: only the entry's first start follows the script; later starts pass. Each attempt appends
{n, stack, start, end, local} to H/spans.jsonl, so a test can check what ran side by side.
"""

from __future__ import annotations

import argparse
import json
import signal
import sys
import time
from pathlib import Path

from foundry import stacks

LABEL = {0: "PASS", 2: "FAIL", 3: "INFRA"}


def main() -> int:
    parser = argparse.ArgumentParser()
    for name in ("--home", "--env", "--stack", "--attempt-id", "--n", "--script"):
        parser.add_argument(name, required=True)
    parser.add_argument("--world")
    parser.add_argument("--local", action="store_true")
    args = parser.parse_args()
    home = Path(args.home)
    script = json.loads(Path(args.script).read_text()) if Path(args.script).is_file() else {}
    plan = dict(script.get(args.n, {}))
    marker = home / f"started-{args.n}"
    if plan.get("once") and marker.exists():
        plan = {}
    marker.touch()
    exit_code = int(plan.get("exit", 0))
    if exit_code == 1:
        print("fake: the setup is broken")
        return 1
    try:
        lock = stacks.StackLock(stacks.Stack(args.env, args.stack), home).acquire()
    except stacks.StackBusy as err:
        print(f"fake: {err}")
        return stacks.BUSY_EXIT
    if exit_code == stacks.BUSY_EXIT:
        lock.release()
        print("fake: busy, as scripted")
        return stacks.BUSY_EXIT

    folder = home / "runs" / args.attempt_id
    folder.mkdir(parents=True)
    start = time.time()

    def finish(code: int) -> int:
        end = time.time()
        (folder / "attempt.json").write_text(
            json.dumps(
                {
                    "label": LABEL[code],
                    "durationMs": int((end - start) * 1000),
                    "world": args.world or "w000",
                }
            )
        )
        with (home / "spans.jsonl").open("a") as out:
            out.write(
                json.dumps(
                    {
                        "n": int(args.n),
                        "stack": args.stack,
                        "start": start,
                        "end": end,
                        "local": args.local,
                    }
                )
                + "\n"
            )
        lock.release()
        return code

    def on_term(_signum: int, _frame: object) -> None:
        if not plan.get("ignore_term"):
            sys.exit(finish(3))

    signal.signal(signal.SIGTERM, on_term)
    print(f"fake: {args.attempt_id} on {args.stack}", flush=True)
    time.sleep(float(plan.get("sleep", 0.1)))
    return finish(exit_code)


if __name__ == "__main__":
    sys.exit(main())
