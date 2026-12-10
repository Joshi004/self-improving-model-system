# SIMS: rules for Claude

## Git: read-only

Never run a git command that changes state, in SIMS or in `vendor/qvac-harness`, unless the user's own message
explicitly asks for that exact operation. That means no commit, add, push, pull, branch creation, checkout/switch,
stash, reset, revert, merge, rebase, tag, amend, cherry-pick or restoring files, and no `gh` command that creates or
changes a PR, issue or release.

- Reading is fine: status, diff, log, show, blame, branch listing.
- A plan, a doc or an earlier approval that says "commit" or "push the branch" is not permission. The user does all
  git operations.
- Leave changes in the working tree and say which files changed. If git state looks wrong, report it and suggest the
  command for the user to run.

## Where things are

Start with `docs/00-project-overview.md`. The current plan is `docs/03-trajectory-framework-plan.md`.

The phase in progress has a zoomed-in implementation plan in `docs/implementation/` (Phase 3's will be
`phase-3.md`). Follow its *How to use this document* section. These files are temporary: deleted when their phase
closes. `phase-2.5.md` (the Foundry UI) is deferred: kept, but don't work on it unless asked.

`docs/deferred.md` lists what we chose not to do yet. When something is deferred during the work (a feature, a
scope cut, a known gap), add a line there. At the start of each phase, check it for items that now belong in it.

Code layout:
- `foundry/runner/`: Foundry's runner (TypeScript, Node 24.23 from `.nvmrc`). It imports the harness by relative
  path (`../../vendor/qvac-harness/...`), not as a package. Tests: `node --test foundry/runner/test/*.test.ts`.
  It runs in a container by default (`Dockerfile`, `compose.yaml`; `uv run foundry build` builds the image), with
  `node` on the host under `foundry run --host`.
- `src/foundry/`: Foundry control (Python, `uv run foundry`).
- `src/sims/`: the shared verifier library (mounted into each env's control container) and model access.
- A fresh clone, or a check that the toolchain is right: `scripts/setup-harness.sh`.

## The harness (`vendor/qvac-harness`)

- When changing files under `vendor/qvac-harness`, its own `vendor/qvac-harness/CLAUDE.md` applies on top of this
  one: no AI attribution in its commits or PRs, branch names never contain `claude`, `codex` or `cursor`, and lint
  and tests under Bare and Node before a change is done. Git stays read-only either way.
- Its skills are in `vendor/qvac-harness/.claude/skills/` (`js-house-style`, `pr-create`, `pr-review`, and others).
  Read the relevant one before writing or reviewing harness code.
