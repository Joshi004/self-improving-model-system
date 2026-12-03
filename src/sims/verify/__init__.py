"""Shared verifier code for every environment and task.

A task's verifier:

    from sims.verify import Change, World

    def verify(world: World):
        targets = ...                       # decided from world.seed(...)
        return world.check([Change("tasks", t, done=True) for t in targets])

check() compares every table and column with the seed (minus what the environment's
verify.toml skips) and fails on any change that is not listed: no verifier has to write,
or can forget, its own "nothing else changed" check.

Standard library only: the control containers mount this folder at /srv/sims/verify.
"""

from .diff import Diff, diff_world
from .expect import Change, Created, Deleted, Expected
from .world import Evaluation, Verdict, World, evaluate, has_snapshot, is_checked, take_snapshot

__all__ = [
    "Change",
    "Created",
    "Deleted",
    "Diff",
    "Evaluation",
    "Expected",
    "Verdict",
    "World",
    "diff_world",
    "evaluate",
    "has_snapshot",
    "is_checked",
    "take_snapshot",
]
