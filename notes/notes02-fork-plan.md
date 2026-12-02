# Notes 02: qvac-harness as a SIMS dependency

Written 2026-12-02. See `notes01.md` for the background.

## Decisions

- SIMS uses **Tether's repo directly**: `tetherto/qvac-harness`, added as a git submodule at `vendor/qvac-harness`.
- **No fork.** If a harness change is needed, make it on a **branch in `tetherto/qvac-harness`** and open a PR. Until it merges, point the submodule at that branch's commit.
- **The submodule is pinned to one commit**, even though it follows `main`. The harness ships nightly, and a trained model learns its exact prompts and formats, so every trajectory records the harness commit. Move the pin forward deliberately.
- The user's own clone (`TetherWorkspace/qvac-harness`) is separate and untouched. SIMS never depends on it.
- Rejected: the npm package `@qvac/harness@1.3.4` (compiled JS; simpler, but no unreleased `main` and no source to branch). It stays a fallback.

### Current pin

| | |
|---|---|
| Path | `vendor/qvac-harness` |
| URL | `git@github.com:tetherto/qvac-harness.git` |
| Commit | `9d7193c8` (2026-12-02, "feat(charts): let create_chart draw a scatter (#1001)") |
| Size | ~27 MB checked out; dependencies not installed yet |

Moving the pin forward:

```bash
cd vendor/qvac-harness && git fetch && git checkout <commit>
cd ../.. && git add vendor/qvac-harness
```

## Bun and Bare: what they are and what they do here

Both are **JavaScript runtimes**: programs that run JS/TS outside a browser, like Node.js. They do different jobs in this repo.

| | Node.js | **Bun** | **Bare** |
|---|---|---|---|
| What it is | The standard JS runtime (V8 + a large built-in library) | A fast all-in-one toolkit: runtime, **package manager**, script runner, test runner, bundler | A **minimal** runtime from Holepunch (the Keet/Pear team, Tether's sister company), built to be **embedded in apps**, including iOS and Android |
| Built-in modules | Many (`fs`, `http`, `crypto`, …) | Node-compatible plus its own | Almost none. Each capability is a separate package (`bare-fs`, `bare-fetch`, …), which is why the harness lists ~30 `bare-*` dependencies. |
| **Role in qvac-harness** | A supported host (`engines.node ^22.21.0 \|\| >=24.9.0`) | **Developer tooling only**: `bun install` (`bun.lock`), `bun run test`, `bun run example`, `machine:graph`. No harness code depends on Bun. | **The main runtime.** The QVAC apps (desktop sidecar, mobile worker) run on Bare, and native addons such as llama.cpp (`@qvac/llm-llamacpp`) load through Bare's addon system. |
| Install? | Yes, ≥24.9 (have 24.1.0) | Yes, 1.4.4 (CI version); needed because we use the source repo | **Probably not separately.** It comes from npm (`bare-runtime-darwin-arm64@1.36.0`). Check for `node_modules/.bin/bare` after install. |

- **Node hosting still uses Bare:** "on Node the SDK runs inference in its own Bare worker" (`lib/sdk-loader.ts`).
- **Bare-only features:** the PDF tool and PDF text extraction, `compare_documents`, sidecar entry points, and the sandbox plugin tests (`docs/runtime-support.md`).
- **For SIMS:** `runner-ts` runs under **Node**, the easiest for the Python side to start. The harness logic is the same JS on either runtime, so trajectories don't depend on this choice.

## Layout

```
SIMS/
 ├─ vendor/qvac-harness/   submodule → tetherto/qvac-harness, pinned commit
 ├─ runner-ts/             package.json: "@qvac/harness": "file:../vendor/qvac-harness"
 │   ├─ openai-round.ts    the remote model callback (modelRound)
 │   └─ run-task.ts        Harness + McpPlugin → trajectory JSON
 └─ src/sims/              Python: envs, verifiers, store; starts runner-ts
```

## Steps

### 0. Add the submodule: ✅ done (pin `9d7193c8`)

### 1. Tools: ✅ done 2026-12-02
- **Node 24.23.0** installed with nvm, **next to** the existing 24.1.0.
  - The nvm default stays **24.1.0**. Other projects, and the global `claude` CLI and `ngrok` installed under 24.1.0, are unaffected.
  - SIMS selects 24.23.0 through `SIMS/.nvmrc`; run `nvm use` in SIMS.
  - In scripts: `export NVM_DIR="$HOME/.nvm"; . /opt/homebrew/opt/nvm/nvm.sh; nvm use 24.23.0`.
- **Bun 1.4.4** installed with `npm i -g bun@1.4.4` under Node 24.23.0 (no `~/.zshrc` edits). It's on PATH only when Node 24.23.0 is active.
- Disk: 57 GB free before install, 58 GB after.

### 2. Baseline, unchanged
1. ✅ `bun install --frozen-lockfile`: 295 packages in 58 s, **no tokens needed**, `node_modules` = **2.0 GB**. CI also runs `bun install --cwd bench/knowledge --frozen-lockfile` (9 packages), which typecheck needs.
2. ✅ Bare **v1.36.0** arrived with the install (`node_modules/.bin/bare`). No separate install.
3. ✅ `bun run typecheck` passes, once the bench/knowledge dependencies are installed.
4. ✅ `bun run test`: **all green in 224 s** (exit 0). It also fetched 1 Python wheel (113 KB) into an ignored folder.

   | Lane | Result | Time |
   |---|---|---|
   | Bare (`test:bare`) | 306/306 pass, 0 flaky, 0 hung | 117.5 s |
   | Node (`test:node`) | 286/286 pass | 95.4 s |
   | Add-ons (`test:addons`) | 54/54 pass | 7.3 s |
5. ✅ `QVAC_MODEL_CACHE_PATH=~/.qvac/models bun run example parallel` on **Qwen3.5-2B** under Bare: **15 s** end to end, no download.
   - Part 1: three tool calls in one round (`stock`, `price`, `lead_time`). The 2B model then asked "what next?" instead of answering, a typical small-model slip.
   - Part 2: two completions at once on one model with `slots: 2` (`["red","blue"]`).
6. ✅ No tracked file in the harness changed (`git status` clean).

**Step 2 done.** The pinned harness installs, typechecks, passes every test lane, and runs a local model on this Mac.

Gotchas for scripts:
- macOS has no `timeout` command.
- Activate Node 24.23.0 first, or `bun` isn't on PATH.

**Done when:** install works, baseline results are written down, and the local model streams an answer.

### 3. Use it as SIMS will (all code in SIMS; harness untouched)
1. **Local model with MCP:** a tiny Python MCP to-do server, plus `McpPlugin` and Qwen3.5-2B. Check the tool names (`todo__…`), what `approve` receives, and what the run log holds.
2. **Remote model through `modelRound`:** `openai-round.ts` against Bitdeer GLM-5.3.
   - First through `CompletionEngine.run`.
   - Then through `Harness.completion` with `agent.ctxSize` and the student's model name.
   - This answers the open questions in notes01 §11.
3. **Trajectory:** turn one run log into a SIMS trajectory JSON and read it end to end.

**Done when:** one task is solved locally and one via GLM, both recorded, and the open questions answered.

### 4. Harness changes, only after step 3
- One small branch per gap actually found in `tetherto/qvac-harness`, for example:
  - context compression (fold) on remote calls,
  - skipping the model lookup for remote runs,
  - an opt-in `openai-round` entry.
- Open a PR. Pin the submodule to the branch commit until it merges, then back to `main`.
- A temporary patch in SIMS (`patch-package` / `bun patch`) is the fallback if a PR is slow.

## Machine limits (M4 Pro, 24 GB RAM)

| Model | Verdict |
|---|---|
| 2B, 4B, 9B (Q4) | Fit easily |
| 27B (Q4) | Tight |
| 35B-A3B | Doesn't fit |

Bigger students are tested on the H100 later.

## Still open
- Approval to install Node ≥24.9 and Bun 1.4.4, and which Node version manager to use.
