"""Where an attempt's code came from, for the event log's header (src/foundry/events.py).

    git_pin(dir)        the commit checked out at dir, and whether it has local changes
    harness_pin()       the harness commit SIMS's own HEAD pins (the submodule entry)
    harness_warnings()  what is off about the harness checkout, for control to print
    env_hash(env)       sha256 over envs/<env>/'s files and the verifier library, as they are on disk
    verdict_hash(env)   sha256 over the env's parts that can change a verdict (a task's worlds.json, 3.4d)
    files_hash(paths)   the same over any paths (the runner image's code, src/foundry/container.py)

Git is only read here (rev-parse, status, ls-tree, ls-files). An env hash describes the env code on disk. A
stack started by `foundry stack up` carries the hash it was started from (src/foundry/stacks.py), and
`foundry run` refuses a stack whose hash differs from the one on disk.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from foundry.task import ROOT

HARNESS_DIR = ROOT / "vendor" / "qvac-harness"
# Code outside envs/<env>/ that an env's containers run: control mounts the verifier library and imports
# it once at start, so a stack started before a library change runs the old code.
SHARED_ENV_CODE = ("src/sims/verify",)
# The parts of envs/<env>/ that can change a verdict: what a reset loads, what the tools do, what control
# checks. Not the page, the README or the tests; and of worlds/ only the world files, so a comment edited
# in the generator or its word lists doesn't make every task's worlds.json stale (found in 3.4c).
VERDICT_PARTS = ("db", "backend", "mcp", "control", "verify.toml")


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


def verdict_hash(env: str, root: Path = ROOT) -> str | None:
    """`sha256:<hex>` over the env's VERDICT_PARTS and its world files (`worlds/wNNN.sql`).

    The world files are picked by name here, not by a git glob: a glob that matched nothing (git run with
    GIT_LITERAL_PATHSPECS, say) would hash nothing and look unchanged. None when there is no world file
    or git cannot list them.
    """
    world = re.compile(rf"^envs/{re.escape(env)}/worlds/w[0-9]{{3}}\.sql$")
    if files_hash([f"envs/{env}/worlds"], root, keep=world.match) is None:
        return None
    parts = [f"envs/{env}/{part}" for part in VERDICT_PARTS]
    worlds_dir = f"envs/{env}/worlds/"
    return files_hash(
        [*parts, f"envs/{env}/worlds"],
        root,
        keep=lambda name: not name.startswith(worlds_dir) or bool(world.match(name)),
    )


def files_hash(
    paths: list[str], root: Path = ROOT, keep: Callable[[str], Any] | None = None
) -> str | None:
    """`sha256:<hex>` over every file git would track under `paths` (tracked or new, not ignored), and
    only those whose repo path `keep` accepts, when it is given.

    Each file adds its path and its bytes, in path order, so a rename changes the hash too.
    None when git cannot list them or finds no file.
    """
    try:
        listed = _git(
            root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *paths
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    names = sorted({p for p in listed.split("\0") if p and (keep is None or keep(p))})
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
