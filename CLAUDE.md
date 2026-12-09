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
