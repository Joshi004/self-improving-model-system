"""Where an attempt's code came from, for the event log's header (src/foundry/events.py).

    git_pin(dir)        the commit checked out at dir, and whether it has local changes
    harness_pin()       the harness commit SIMS's own HEAD pins (the submodule entry)
    harness_warnings()  what is off about the harness checkout, for control to print
    env_hash(env)       sha256 over envs/<env>/'s files and the verifier library, as they are on disk
    files_hash(paths)   the same over any paths (the runner image's code, src/foundry/container.py)

Git is only read here (rev-parse, status, ls-tree, ls-files). An env hash describes the env code on disk. A
stack started by `foundry stack up` carries the hash it was started from (src/foundry/stacks.py), and
`foundry run` refuses a stack whose hash differs from the one on disk.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path
from typing import Any

from foundry.task import ROOT

HARNESS_DIR = ROOT / "vendor" / "qvac-harness"
# Code outside envs/<env>/ that an env's containers run: control mounts the verifier library and imports
# it once at start, so a stack started before a library change runs the old code.
SHARED_ENV_CODE = ("src/sims/verify",)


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


def harness_pin(root: Path = ROOT) -> str | None:
    """The commit SIMS's HEAD records for vendor/qvac-harness, as scripts/setup-harness.sh reads it.

    None when git cannot tell (no git, no commit, no submodule entry).
    """
    try:
        entry = _git(root, "ls-tree", "HEAD", str(HARNESS_DIR.relative_to(root))).split()
    except (OSError, subprocess.CalledProcessError, ValueError):
        return None
    # `160000 commit <sha>\tvendor/qvac-harness`
    return entry[2] if len(entry) >= 3 and entry[1] == "commit" else None


def harness_warnings(harness: dict[str, Any]) -> list[str]:
    """What is off about the harness an attempt runs on; `harness` is the header's (commit, dirty, pinned).

    Only warned about and recorded, never refused (owner, 2026-12-09): the harness changes often.
    An attempt on a harness with local changes, or off the pin, is a development run.
    """
    commit, dirty, pinned = harness.get("commit"), harness.get("dirty"), harness.get("pinned")
    warnings: list[str] = []
    if commit is None or dirty is None:
        warnings.append("harness version unknown: git cannot read vendor/qvac-harness")
    if dirty:
        warnings.append("harness has local changes: a development run")
    if commit and pinned and commit != pinned:
        warnings.append(f"harness at {commit[:12]}, SIMS pins {pinned[:12]}: a development run")
    if pinned is None:
        warnings.append("SIMS's pin of the harness is unknown")
    return warnings


def env_hash(env: str, root: Path = ROOT) -> str | None:
    """`sha256:<hex>` over every file git would track in envs/<env>/ and in SHARED_ENV_CODE (tracked or
    new, not ignored): the code a stack of the env runs.

    None when git cannot list envs/<env>/ or it has no file.
    """
    if files_hash([f"envs/{env}"], root) is None:
        return None
    return files_hash([f"envs/{env}", *SHARED_ENV_CODE], root)


def files_hash(paths: list[str], root: Path = ROOT) -> str | None:
    """`sha256:<hex>` over every file git would track under `paths` (tracked or new, not ignored).

    Each file adds its path and its bytes, in path order, so a rename changes the hash too.
    None when git cannot list them or finds no file.
    """
    try:
        listed = _git(
            root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    names = sorted({p for p in listed.split("\0") if p})
    if not names:
        return None
    digest = hashlib.sha256()
    for name in names:
        file = root / name
        if not file.is_file():  # listed but deleted in the working tree
            continue
        digest.update(name.encode() + b"\0")
        digest.update(file.read_bytes() + b"\0")
    return f"sha256:{digest.hexdigest()}"
