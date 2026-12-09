"""Which model an attempt uses: one entry of config/runner.json (config/README.md).

Control only picks the entry and fills in the top-level budget when a remote entry has none; the
entry goes into spec.json as it is, and the runner checks its fields (foundry/runner/models.ts,
parseEntry), the same checks the config file has always had.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from foundry.task import ROOT

RUNNER_CONFIG = ROOT / "config" / "runner.json"


class ModelChoiceError(ValueError):
    """config/runner.json cannot be read, or names no such model."""


@dataclass(frozen=True)
class ModelChoice:
    name: str
    # who chose it: the file's "model", or `--model` for this run
    source: Literal["config", "--model"]
    # the entry as in the file, with the top-level budget filled in for a remote entry
    entry: dict[str, Any]

    @property
    def remote(self) -> bool:
        return self.entry.get("type") == "remote"

    def as_spec(self) -> dict[str, Any]:
        return {"name": self.name, "source": self.source, "entry": self.entry}


def choose_model(override: str | None = None, file: Path = RUNNER_CONFIG) -> ModelChoice:
    try:
        config = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ModelChoiceError(f"{file}: {err}") from err
    models = config.get("models") if isinstance(config, dict) else None
    if not isinstance(models, dict):
        raise ModelChoiceError(f"{file}: models must be an object")

    name = (override or "").strip() or config.get("model")
    source: Literal["config", "--model"] = "--model" if (override or "").strip() else "config"
    entry = models.get(name) if isinstance(name, str) else None
    if not isinstance(entry, dict):
        where = "--model" if source == "--model" else f"{file.name}: model"
        raise ModelChoiceError(f"{where}: unknown model {name!r}; known: {', '.join(models)}")

    entry = copy.deepcopy(entry)
    if entry.get("type") == "remote" and "budget" not in entry and "budget" in config:
        entry["budget"] = copy.deepcopy(config["budget"])
    return ModelChoice(name=name, source=source, entry=entry)
