# Notes 05: Phase 3 (stacks, batches and the first task set)

Phase 3's notes. Each section is added as its sub-phase closes (see `docs/implementation/phase-3.md`).

## 1. The platform line (sub-phase 3.0)

2026-12-10. What the harness's `platform` setting controls, how others handle the OS in agent prompts and
training data, and the decision (D1).

### 1.1 Two different "platforms" in the harness

Read at the harness pin `9f36786d`. The harness keeps two separate things apart.

**The declared platform**: the `platform` option of `new Harness({ platform })`. It defaults to the real OS
(`os.platform()`, through `SkillsHost._currentPlatform()` in `lib/skills-host/index.ts`). It decides only what the
model is told and offered:

| Use | Where | What it does |
|---|---|---|
| The prompt line | `lib/prompt.ts` (`PLATFORM_LABELS`, `systemPromptParts`) | "You run on macOS / Linux / Windows / iOS / Android." Added in `1f3817cb` (Oct 2026, QVAC-26426): without it a model assumed a Mac and suggested `osascript` or `icalBuddy` on Linux. An unknown value prints no line. |
| Which skills are offered | `lib/skills-host/index.ts`, `lib/tools/skills/catalog-loader.ts`, `skill-state.ts` (`supportsPlatform`) | Each skill's front matter lists its platforms; a skill not listed for the platform is not offered. A skill with no list is offered nowhere; overlay (user) skills default to all five. |
| Skill readiness | `lib/tools/skills/catalog.ts`, `bin-check.ts`, `skill-state.ts` | Version and credential probes run only for skills the platform allows; on `win32` a required program is also looked for as `.exe`, `.cmd`, `.bat`. The search itself uses the real `PATH`. |
| Plumbing that carries it | `lib/harness.ts`, `lib/residency/`, `lib/capabilities/completion-engine/` (`loop.ts`, `actors/preparing.ts`), `lib/agent/resolve.ts`, `lib/contract/agent.ts`, `lib/capabilities/agent-ports.ts` | Passes the declared platform from the harness to the prompt builder on every turn. |
| Reporting | `lib/connect.ts`, `lib/serve/skills.ts`, `lib/serve/requests.ts`, `schema/harness.ts`, `spec/` | Lists each skill's platforms to the host app. |

The bundled skills (`@qvac/skills`, 22 of them):
- macOS only: `apple-notes`, `apple-reminders`;
- all five platforms: `diagrams`, `excel`, `github`, `notion`, `pdf`, `presentations`, `spotify`, `weather`, `word`;
- desktop only (macOS, Linux, Windows): the rest, among them the Google skills, `gmail`, `asana`, `browser`,
  `obsidian`.

**The real platform**: `process.platform` / `os.platform()`. Whatever the option says, the real OS decides:

| Use | Where |
|---|---|
| How `exec` starts processes (process groups off on Windows) | `lib/tools/exec/runner.ts` (takes an optional override that nothing in the harness passes), `bare-runtime.ts` |
| The environment a command gets (Windows and Linux extras; Homebrew on `PATH` on macOS) | `lib/helpers/spawn-path.ts` |
| The sandboxes (Seatbelt, bubblewrap, AppContainer), each refusing to start on another OS | `plugins/sandbox-macos`, `sandbox-linux`, `sandbox-windows` |
| Case-insensitive paths on macOS and Windows | `lib/tools/fs/scope.ts` |
| Hardware and memory reads, the capability profile, GPU choice, Android CPU and KV-cache settings, the OpenCL cache | `lib/harness.ts` (`PlatformReads`), `lib/hardware/`, `lib/models/` |
| Where the SDK keeps its files; a Metal setting on macOS | `lib/sdk-storage.ts` |
| Plugin internals (LSP, Obsidian, music, external agents, command hooks) | `plugins/*` |

The rest of the grep hits are tests, `bench/` and examples.

So the harness picks the tools from the declared platform, and the model is told the platform so it does not reach
for another machine's commands. Declaring a platform that is not the real one gives a mismatch: in a Linux
container, `platform: 'darwin'` would offer `apple-notes` and say "macOS", and then `osascript` would not exist.

**Foundry today:** the runner builds `new Harness()` with no options (`foundry/runner/attempt.ts`) and offers no
skills. So the declared platform is the real one: "Linux" in the runner's container, "macOS" under `--host`. Its only
effect today is the prompt line. The runner records `process.platform` in its `runner start` event.

### 1.2 How others handle it

From a survey of harness source code and papers (2026-12-10).

**Harnesses tell the model the real OS. None fakes it or varies it.**
- Claude Code: an environment block (`Platform`, `Shell`, `OS Version`); a PowerShell tool on Windows.
- Codex CLI: `<environment_context>` with the shell and its version; extra Windows rules in the shell tool.
- Gemini CLI: "My operating system is: …"; the shell tool runs `powershell.exe` on Windows, `bash -c` elsewhere.
- Cline, Goose, Aider, mini-swe-agent: an OS or shell line, and OS-specific command advice. Cline's source warns
  that a model's bash habits under Windows `cmd` can hand `rmdir /s /q` the root of the drive.
- OpenHands: a different terminal tool description and backend on Windows.

**Trajectory datasets.**
- Terminal and coding data is Linux only, and the gap is accepted: NVIDIA Nemotron-Terminal (arXiv 2602.21193),
  the SWE datasets, DeepSeek-V4.1-Flash (arXiv 2609.19969: "all scaffolds run in Linux task containers").
- GUI agents that must work on several OSes collect real data on each: ScaleCUA (arXiv 2509.15221), OS-Atlas,
  UI-TARS. ScaleCUA still reports weaker macOS results.
- Robustness comes from varying what does not change the answer: Kimi K2 (arXiv 2507.20534) varies system prompts
  and tool sets; MiniMax M2 trains against changes in the system prompt, the tools and the environment after its
  scores fell when the scaffold changed; Simia-SFT (arXiv 2511.01824) edits system prompts to match the deployment
  environment.

**Cross-platform evidence.** GPT-4o: 84% on Bash against 64% on PowerShell, zero-shot (arXiv 2405.06807). Models
fine-tuned on one scaffold drop on others (arXiv 2608.06113). No published study trains on Linux shell data and
tests on Windows, or compares keeping the OS line with removing it.

### 1.3 What it means for SIMS

Whether a different OS line would spoil a trajectory depends on whether anything in the task depends on the OS:
- **MCP-only tasks** (the to-do app, the calendar): the env's MCP server behaves the same whatever the line says.
  The line changes nothing in the trajectory.
- **`exec`, file and OS-specific skill tasks** (later phases): the trajectory depends on the real machine. The line
  must be true, or the data is wrong.

### 1.4 Decision (D1)

Decided by the owner on 2026-12-10: **the line states the real host the attempt ran on.** The harness's default is
kept: no `platform` option is passed, and the harness is not changed.
- Container attempts say Linux; `--host` attempts (the local student in 3.7) say macOS. Each attempt's log records
  it.
- Nothing to build: this is today's behaviour.
- Later, if the student needs other OSes in its data, they come from running on those OSes for real (a Windows
  machine or VM), with each trajectory tagged by its OS, and the student evaluated on each OS apart.
- Considered and not taken now: declaring the student's deployment platforms, varied across attempts. It would be
  sound for MCP-only tasks, but not for later task kinds, and it can be revisited before Phase 7 builds training
  data.
