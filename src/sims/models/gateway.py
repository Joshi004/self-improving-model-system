"""Client for the GPU cluster gateway, reached through the SSH tunnel.

Qwen3.8 there is a queued job (submit, poll, download), not an OpenAI chat endpoint, and it
takes no `tools`. The live API guide is at `GET /v1/guide`.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any, Self

import httpx

from sims.config import Settings

QWEN38_MAX_TOKENS = 49152


class GatewayError(Exception):
    pass


class GatewayClient:
    def __init__(self, settings: Settings, timeout_s: float = 30.0):
        self._http = httpx.AsyncClient(base_url=settings.gpu_api_base_url, timeout=timeout_s)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._http.aclose()

    async def _get_json(self, path: str) -> dict[str, Any]:
        try:
            resp = await self._http.get(path)
        except httpx.TransportError as exc:
            raise GatewayError(
                f"Gateway unreachable at {self._http.base_url} (is the SSH tunnel up?): {exc!r}"
            ) from exc
        if resp.status_code != 200:
            raise GatewayError(f"GET {path} -> HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    async def health(self) -> dict[str, Any]:
        return await self._get_json("/v1/health")

    async def qwen38_server(self) -> dict[str, Any]:
        """Server state: `stopped`, `starting` or `ready`."""
        return await self._get_json("/v1/qwen38/server")

    async def qwen38_warm(self) -> dict[str, Any]:
        resp = await self._http.post("/v1/qwen38/server/warm")
        if resp.status_code >= 300:
            raise GatewayError(f"warm -> HTTP {resp.status_code}: {resp.text[:300]}")
        return resp.json() if resp.content else {}

    async def qwen38_generate(
        self,
        messages: list[dict[str, Any]],
        *,
        json_schema: dict[str, Any] | None = None,
        thinking: bool = True,
        include_reasoning: bool = False,
        max_tokens: int = 4096,
        timeout_s: float = 1800.0,
        **params: Any,
    ) -> dict[str, Any]:
        """Submits one request, waits for it, and returns the downloaded result JSON.

        The default timeout allows for a cold start (3 to 10 minutes) plus generation.
        """
        body: dict[str, Any] = {
            "messages": messages,
            "thinking": thinking,
            "include_reasoning": include_reasoning,
            "max_tokens": min(max_tokens, QWEN38_MAX_TOKENS),
            **params,
        }
        if json_schema is not None:
            body["json_schema"] = json_schema
        resp = await self._http.post(
            "/v1/qwen38/generate", json=body, headers={"Idempotency-Key": str(uuid.uuid4())}
        )
        if resp.status_code >= 300:
            raise GatewayError(f"submit -> HTTP {resp.status_code}: {resp.text[:500]}")
        job_id = resp.json()["job_id"]

        deadline = time.monotonic() + timeout_s
        while True:
            status = await self._get_json(f"/v1/jobs/{job_id}")
            state = status.get("status")
            if state == "succeeded":
                break
            if state == "failed":
                raise GatewayError(f"job {job_id} failed: {str(status)[:500]}")
            if time.monotonic() > deadline:
                raise GatewayError(f"job {job_id} still {state} after {timeout_s:.0f}s")
            # The guide: poll every 2-3 s once running, every 10-15 s while queued.
            await asyncio.sleep(3 if state == "running" else 10)
        return await self._get_json(f"/v1/jobs/{job_id}/result")
