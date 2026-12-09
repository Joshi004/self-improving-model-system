"""Where an attempt's code came from, for the event log's header (src/foundry/events.py).

    git_pin(dir)   the commit checked out at dir, and whether it has local changes
    env_hash(env)  sha256 over envs/<env>/'s files as they are on disk

Git is only read here (rev-parse, status, ls-files). An env hash describes the env code on disk, not
what the running containers were built from; one fresh stack per attempt comes in Phase 3.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from foundry.task import ROOT

HARNESS_DIR = ROOT / "vendor" / "qvac-harness"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout


def git_pin(directory: Path) -> dict[str, Any]:
    """`{commit, dirty}`; either is None when git cannot tell (no git, not a checkout)."""
    commit: str | None = None
    dirty: bool | None = None
    try:
        commit = _git(directory, "rev-parse", "HEAD").strip()
    except (OSError, subprocess.CalledProcessError):
        pass
    try:
        dirty = bool(_git(directory, "status", "--porcelain").strip())
    except (OSError, subprocess.CalledProcessError):
        pass
    return {"commit": commit, "dirty": dirty}


def env_hash(env: str, root: Path = ROOT) -> str | None:
    """`sha256:<hex>` over every file git would track in envs/<env>/ (tracked or new, not ignored).

    Each file adds its path and its bytes, in path order, so a rename changes the hash too.
    None when git cannot list the folder.
    """
    folder = f"envs/{env}"
    try:
        listed = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", folder)
    except (OSError, subprocess.CalledProcessError):
        return None
    paths = sorted({p for p in listed.split("\0") if p})
    if not paths:
        return None
    digest = hashlib.sha256()
    for path in paths:
        file = root / path
        if not file.is_file():  # listed but deleted in the working tree
            continue
        digest.update(path.encode() + b"\0")
        digest.update(file.read_bytes() + b"\0")
    return f"sha256:{digest.hexdigest()}"
