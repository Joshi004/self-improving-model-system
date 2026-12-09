"""Checks that SIMS can reach its models.

    uv run python -m sims.check            # Bitdeer tool-call round trip + gateway health
    uv run python -m sims.check --qwen     # also one real Qwen3.8 request (may cold-start, minutes)

The Bitdeer check is two small paid calls (a few hundred tokens).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from sims.config import load_settings
from sims.models.bitdeer import BitdeerClient, BitdeerError
from sims.models.gateway import GatewayClient, GatewayError

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "complete_task",
            "description": "Mark a task done.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "integer"}},
                "required": ["task_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_tag",
            "description": "Add a tag to a task.",
            "parameters": {
                "type": "object",
                "properties": {"task_id": {"type": "integer"}, "tag": {"type": "string"}},
                "required": ["task_id", "tag"],
            },
        },
    },
]
FAKE_RESULTS = {"complete_task": '{"ok": true}', "add_tag": '{"ok": true}'}


async def check_bitdeer() -> bool:
    settings = load_settings()
    try:
        async with BitdeerClient(settings) as client:
            messages = [
                {"role": "system", "content": "You manage a to-do list using the tools provided."},
                {"role": "user", "content": "Mark task 7 as done, then tag it 'late'."},
            ]
            first = await client.chat(messages, tools=TOOLS, max_tokens=2048)
            calls = [
                (c["function"]["name"], json.loads(c["function"]["arguments"]))
                for c in first.tool_calls
            ]
            print(f"  turn 1: {first.latency_s:.2f}s, tool calls: {calls}")
            if {name for name, _ in calls} != {"complete_task", "add_tag"}:
                print("  FAIL: expected calls to complete_task and add_tag")
                return False

            messages.append(
                {
                    "role": "assistant",
                    "content": first.message.get("content") or "",
                    "tool_calls": first.tool_calls,
                }
            )
            for call in first.tool_calls:
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call["id"],
                        "content": FAKE_RESULTS[call["function"]["name"]],
                    }
                )
            second = await client.chat(messages, tools=TOOLS, max_tokens=1024)
            print(
                f"  turn 2: {second.latency_s:.2f}s, finish={second.finish_reason}, "
                f"answer={(second.message.get('content') or '')[:80]!r}"
            )
            return second.finish_reason == "stop"
    except BitdeerError as exc:
        print(f"  FAIL: {exc}")
        return False


async def check_gateway(run_qwen: bool) -> bool:
    settings = load_settings()
    try:
        async with GatewayClient(settings) as gw:
            print(f"  health: {await gw.health()}")
            print(f"  qwen38 server: {await gw.qwen38_server()}")
            if run_qwen:
                print("  sending one Qwen3.8 request (a stopped server takes 3-10 min to start)...")
                result = await gw.qwen38_generate(
                    [{"role": "user", "content": "Reply with the single word: ready"}],
                    thinking=False,
                    max_tokens=16,
                )
                print(
                    f"  qwen38 answer: {result.get('content')!r}, timings: {result.get('timings')}"
                )
        return True
    except GatewayError as exc:
        print(f"  FAIL: {exc}")
        return False


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--qwen", action="store_true", help="also run one real Qwen3.8 request")
    parser.add_argument("--skip-bitdeer", action="store_true")
    args = parser.parse_args()

    ok = True
    if not args.skip_bitdeer:
        print("Bitdeer (GLM-5.3, tool calling):")
        ok &= await check_bitdeer()
    print("GPU gateway:")
    ok &= await check_gateway(args.qwen)
    print("ALL OK" if ok else "SOME CHECKS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
