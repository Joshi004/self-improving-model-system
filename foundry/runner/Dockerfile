# Foundry's runner: the qvac-harness loop for one attempt, in a throwaway Linux container (phase 2.5).
#
# Built from the SIMS root, which `uv run foundry build` (src/foundry/container.py) does, with the tag
# it computes (harness commit + a hash of the runner code):
#
#   docker build -f foundry/runner/Dockerfile -t <tag> .
#
# Only what Dockerfile.dockerignore lets through reaches the build: the harness (without its
# node_modules), the runner, .nvmrc and config/runner.json. The layout keeps foundry/runner/ and
# vendor/qvac-harness/ side by side, as the runner imports the harness by relative path.

# NODE_VERSION equals .nvmrc and BUN_VERSION scripts/setup-harness.sh (tests/test_runner_container.py)
ARG NODE_VERSION=24.23.0
ARG BUN_VERSION=1.4.4

FROM oven/bun:${BUN_VERSION}-debian AS bun

# Debian, not Alpine: the harness's native packages ship glibc builds only
FROM node:${NODE_VERSION}-bookworm-slim
COPY --from=bun /usr/local/bin/bun /usr/local/bin/bun

WORKDIR /sims

# the harness's dependencies, installed here for Linux (the Mac's node_modules has darwin builds);
# this layer is rebuilt only when the lockfile or its settings change
COPY vendor/qvac-harness/package.json vendor/qvac-harness/bun.lock vendor/qvac-harness/bunfig.toml vendor/qvac-harness/
COPY vendor/qvac-harness/patches/ vendor/qvac-harness/patches/
RUN cd vendor/qvac-harness && bun install --frozen-lockfile

COPY vendor/qvac-harness/ vendor/qvac-harness/
COPY .nvmrc ./
COPY config/runner.json config/
# the runner, its tests included, so they can run on Linux in the image
COPY foundry/runner/ foundry/runner/

# the attempt's folder (spec.json, events.jsonl) is mounted at /attempt, an empty workspace at /workspace
ENTRYPOINT ["node", "foundry/runner/run.ts"]
