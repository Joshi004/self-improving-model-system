---
name: model-access
description: How SIMS reaches its language models — Bitdeer GLM-5.3 (OpenAI-compatible, native tool calling) and the self-hosted Qwen3.8 on the GPU cluster gateway via SSH tunnel. Use before writing any code that calls a model, when a model call fails, or when checking connectivity.
---

# Reaching models from SIMS

## The two providers

| | Bitdeer GLM-5.3 | Qwen3.8-27B (GPU gateway) |
|---|---|---|
| Client | `sims.models.bitdeer.BitdeerClient` (Python); `foundry/runner/openai-round.ts` for harness runs | `sims.models.gateway.GatewayClient` |
| Protocol | OpenAI chat completions | Queued job: submit → poll → download |
| Tool calling | Native (`tools`, `tool_calls`, `role: tool`) | None; only `json_schema` |
| Latency | ~0.3–2 s per turn | Seconds once warm; 3–10 min cold start |
| Cost | Paid per token | Free, but one shared H100 (max 8 concurrent) |
| Use for | Agent runs, task/env building (steps 1–6) | Self-generated trajectories later (steps 7–8) |

Agent loops use Bitdeer. Use the gateway only when the task needs the self-hosted model.

## Configuration

Settings come only from `SIMS/.env` (template: `.env.example`), loaded by `sims.config.load_settings()`:

- `BITDEER_API_KEY` — SIMS's own key, not shared with any other project. Never print, log, or
  copy it; never read it from another project's `.env`.
- `BITDEER_BASE_URL`, `BITDEER_MODEL` (`zai-org/GLM-5.3`; `zai-org/GLM-5.3-Flash` is the cheaper one),
  `BITDEER_MAX_CONCURRENCY` (default 4).
- `GPU_API_BASE_URL` — `http://localhost:18012`, the SSH tunnel to the cluster gateway.

`BitdeerClient` refuses to send the key to any host except `api-inference.bitdeer.ai`. Keep that guard.

## Check connectivity first

```bash
uv run python -m sims.check               # Bitdeer round trip (2 tiny paid calls) + gateway health
uv run python -m sims.check --qwen        # also a real Qwen3.8 request (may cold-start)
uv run python -m sims.check --skip-bitdeer
```

## If something fails

- **Gateway unreachable:** the tunnel is a macOS background service installed from the
  VisioStudio repo (`com.visiostudio.gpu-tunnel`). Check it with
  `launchctl print gui/$(id -u)/com.visiostudio.gpu-tunnel | grep state` and the log at
  `~/Library/Logs/visio-gpu-tunnel.log`. Restart: `launchctl kickstart -k gui/$(id -u)/com.visiostudio.gpu-tunnel`.
  Ask the user before restarting it, because VisioStudio uses the same tunnel.
- **Gateway API details:** `curl -s http://localhost:18012/v1/guide` is the live, authoritative guide.
  Re-read it rather than trusting remembered limits.
- **Bitdeer 401/403:** the key in `SIMS/.env` is missing or wrong; ask the user, don't hunt for keys elsewhere.
- **Bitdeer 429/5xx:** `BitdeerError.retryable` is true; back off and retry. Lower `BITDEER_MAX_CONCURRENCY`
  if it keeps happening.

## Rules for code that calls models

- Go through these clients; don't add a second HTTP path to the same provider. Harness runs (TypeScript) use
  `foundry/runner/openai-round.ts`, which keeps the same host guard and retry rules; which model a run uses, and every
  remote model's settings, are in `config/runner.json` (see `config/README.md`).
- GLM-5.3 on Bitdeer cannot turn thinking off (every switch tried is ignored or 400s; notes04 §6). Budget
  output caps with room for thinking.
- Keep `ChatResponse.raw` — trajectories record the exact response, plus model name, sampling params and latency.
- Warm Qwen3.8 (`qwen38_warm()`) before a batch; it stops after 20 idle minutes.
