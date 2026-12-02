"""OpenAI-compatible chat client for Bitdeer (GLM-5.3), with native tool calling.

Returns the raw response JSON so trajectories can record exactly what the model sent.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Self
from urllib.parse import urlparse

import httpx

from sims.config import Settings

ALLOWED_KEY_HOST = "api-inference.bitdeer.ai"


class BitdeerError(Exception):
    def __init__(self, message: str, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class ChatResponse:
    raw: dict[str, Any]
    latency_s: float

    @property
    def message(self) -> dict[str, Any]:
        return self.raw["choices"][0]["message"]

    @property
    def finish_reason(self) -> str | None:
        return self.raw["choices"][0].get("finish_reason")

    @property
    def tool_calls(self) -> list[dict[str, Any]]:
        return self.message.get("tool_calls") or []

    @property
    def usage(self) -> dict[str, Any]:
        return self.raw.get("usage") or {}


class BitdeerClient:
    def __init__(self, settings: Settings, timeout_s: float = 300.0):
        if not settings.bitdeer_api_key:
            raise BitdeerError("BITDEER_API_KEY is not set in SIMS/.env")
        host = urlparse(settings.bitdeer_base_url).hostname
        if host != ALLOWED_KEY_HOST:
            raise BitdeerError(
                f"Refusing to send the Bitdeer key to {host!r}; only {ALLOWED_KEY_HOST} is allowed"
            )
        self.model = settings.bitdeer_model
        self._limit = asyncio.Semaphore(settings.bitdeer_max_concurrency)
        self._http = httpx.AsyncClient(
            base_url=settings.bitdeer_base_url,
            headers={"Authorization": f"Bearer {settings.bitdeer_api_key}"},
            timeout=timeout_s,
            follow_redirects=False,
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        **params: Any,
    ) -> ChatResponse:
        body: dict[str, Any] = {"model": model or self.model, "messages": messages, **params}
        if tools:
            body["tools"] = tools
        async with self._limit:
            started = time.monotonic()
            try:
                resp = await self._http.post("/chat/completions", json=body)
            except httpx.TransportError as exc:
                raise BitdeerError(f"Bitdeer unreachable: {exc!r}", retryable=True) from exc
            latency = time.monotonic() - started
        if resp.status_code != 200:
            retryable = resp.status_code == 429 or resp.status_code >= 500
            raise BitdeerError(
                f"Bitdeer HTTP {resp.status_code}: {resp.text[:500]}",
                status_code=resp.status_code,
                retryable=retryable,
            )
        raw = resp.json()
        if not raw.get("choices"):
            raise BitdeerError(f"Bitdeer answer has no choices: {str(raw)[:500]}", retryable=True)
        return ChatResponse(raw=raw, latency_s=latency)
