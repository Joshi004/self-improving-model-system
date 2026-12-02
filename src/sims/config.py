from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    bitdeer_api_key: str
    bitdeer_base_url: str
    bitdeer_model: str
    bitdeer_max_concurrency: int
    gpu_api_base_url: str


def load_settings() -> Settings:
    # Only SIMS's own .env is read, so another project's keys can never leak in.
    load_dotenv(PROJECT_ROOT / ".env", override=False)
    return Settings(
        bitdeer_api_key=os.environ.get("BITDEER_API_KEY", "").strip(),
        bitdeer_base_url=os.environ.get(
            "BITDEER_BASE_URL", "https://api-inference.bitdeer.ai/v1"
        ).rstrip("/"),
        bitdeer_model=os.environ.get("BITDEER_MODEL", "zai-org/GLM-5.3"),
        bitdeer_max_concurrency=int(os.environ.get("BITDEER_MAX_CONCURRENCY", "4")),
        gpu_api_base_url=os.environ.get("GPU_API_BASE_URL", "http://localhost:18012").rstrip("/"),
    )
