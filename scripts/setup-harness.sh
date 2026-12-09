#!/usr/bin/env bash
# Sets up the harness and the Foundry runner on a fresh clone, and checks an existing one.
#
#   scripts/setup-harness.sh
#
# Needs git, uv and Docker. It builds the runner's image (the harness installed for Linux inside it)
# and runs the runner's tests in it. Node and Bun are needed only to run the runner on this machine
# (`uv run foundry run --host`, as local models need): when they are the right versions, it also
# installs the harness's dependencies here and runs the runner's tests here; otherwise it says how
# to install them and goes on.
#
# It never moves an existing harness checkout and installs no tools itself.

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

step "python (uv)"
command -v uv >/dev/null || fail "uv not found: 'uv run foundry' needs it (https://docs.astral.sh/uv/)"
uv sync

step "runner image (docker)"
docker version --format 'docker {{.Server.Version}}' ||
  fail "docker does not answer: install Docker and start it"
tag=$(uv run foundry build)
echo "image $tag"

step "runner tests, in the image (Linux)"
docker run --rm --entrypoint node "$tag" --test 'foundry/runner/test/*.test.ts'

step "host toolchain (only for --host runs)"
host_ok=1
want_node="v$(tr -d '[:space:]' <.nvmrc)"
if [ -s "${NVM_DIR:-$HOME/.nvm}/nvm.sh" ]; then
  # nvm.sh reads unset variables, so relax -u while it runs
  set +u
  . "${NVM_DIR:-$HOME/.nvm}/nvm.sh"
  nvm use >/dev/null 2>&1 || true
  set -u
fi
have_node=$(node -v 2>/dev/null || true)
if [ "$have_node" != "$want_node" ]; then
  warn "need Node $want_node for --host runs, found '${have_node:-none}' (nvm install && nvm use)"
  host_ok=0
fi
have_bun=$(bun --version 2>/dev/null || true)
if [ "$have_bun" != "$BUN_VERSION" ]; then
  warn "need Bun $BUN_VERSION for --host runs, found '${have_bun:-none}' (under Node $want_node: npm i -g bun@$BUN_VERSION)"
  host_ok=0
fi

if [ "$host_ok" = 1 ]; then
  echo "node $have_node, bun $have_bun"
  step "harness dependencies, on this machine"
  (cd "$HARNESS" && bun install --frozen-lockfile)
  step "runner tests, on this machine"
  node --test foundry/runner/test/*.test.ts
else
  echo "skipped: the runner runs in its container; --host runs need the tools above"
fi

step "done"
