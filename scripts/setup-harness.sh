#!/usr/bin/env bash
# Sets up the harness and the Foundry runner on a fresh clone, and checks an existing one.
#
#   scripts/setup-harness.sh
#
# It never moves an existing harness checkout and installs no tools: when Node or Bun is
# missing or the wrong version, it says how to install it and stops.

set -euo pipefail

BUN_VERSION=1.4.4 # the harness CI's version (vendor/qvac-harness/.github/workflows/ci.yml)
HARNESS=vendor/qvac-harness

cd "$(dirname "$0")/.."

step() { printf '\n== %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
fail() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

step "harness submodule"
if [ ! -e "$HARNESS/.git" ]; then
  git submodule update --init "$HARNESS"
fi
pin=$(git ls-tree HEAD "$HARNESS" | awk '{print $3}')
head=$(git -C "$HARNESS" rev-parse HEAD)
if [ "$pin" != "$head" ]; then
  warn "the harness is at $head but SIMS pins $pin"
fi
if [ -n "$(git -C "$HARNESS" status --porcelain)" ]; then
  warn "the harness checkout has local changes: attempts on it are development runs"
fi
echo "harness at $head"

step "node (.nvmrc)"
want_node="v$(tr -d '[:space:]' <.nvmrc)"
if [ -s "${NVM_DIR:-$HOME/.nvm}/nvm.sh" ]; then
  # nvm.sh reads unset variables, so relax -u while it runs
  set +u
  . "${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  nvm use >/dev/null || fail "nvm has no Node $want_node: run 'nvm install' in SIMS"
  set -u
fi
have_node=$(node -v 2>/dev/null || true)
[ "$have_node" = "$want_node" ] || fail "need Node $want_node, found '${have_node:-none}' (nvm install && nvm use)"
echo "node $have_node"

step "bun"
have_bun=$(bun --version 2>/dev/null || true)
[ "$have_bun" = "$BUN_VERSION" ] ||
  fail "need Bun $BUN_VERSION, found '${have_bun:-none}' (under Node $want_node: npm i -g bun@$BUN_VERSION)"
echo "bun $have_bun"

step "harness dependencies"
(cd "$HARNESS" && bun install --frozen-lockfile)

step "python (uv)"
if command -v uv >/dev/null; then
  uv sync
else
  warn "uv not found: 'uv run foundry' and the Python tests need it (https://docs.astral.sh/uv/)"
fi

step "runner tests"
node --test foundry/runner/test/*.test.ts

step "done"
