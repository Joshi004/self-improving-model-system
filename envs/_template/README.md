# Environment template

Copied from `envs/todo` (2026-12-03). The generic parts are ready to use; the app-specific parts are skeletons that point to the to-do app's version. **No code generator yet.**

| Part | State |
|---|---|
| `control/` | **Generic, use as is.** Reset clears every table and re-runs `db/seed.sql`; verify loads `tasks/<app>/<id>/verifier.py`. Set `SIMS_ENV_NAME`. |
| `compose.yaml`, `.env.example` | Generic: replace `APP` / `APP_` with the app name. Keep the two networks (`app` for every service, `agent` for `mcp` only: Foundry's runner joins it) and the MCP service's name `mcp` on port 8000, which Foundry reaches as `http://mcp:8000/mcp`. For Foundry's stacks (`uv run foundry stack up <app> -n N`), keep the ports as `${APP_*_PORT-default}` (an empty value means any free port), the `image:` names with `${SIMS_IMAGE_TAG:-dev}` (replace `app` with the app name) and the `sims.env-hash` label on `control`. |
| `tests/conftest.py` | Generic: the `api` and `control` fixtures (reset before each test). |
| `frontend/` | Shell: Vite + React + Tailwind + TanStack Query, nginx, the typed client and `useHighlights`. Write `src/App.tsx`. |
| `backend/`, `mcp/`, `db/` | Skeletons: write the schema, seed, routes and tools. |

## New environment checklist

1. `cp -r envs/_template envs/<app>`, then replace `APP` / `APP_` everywhere.
2. `db/schema.sql`: the tables (each with a single-column primary key), plus `activity`. `db/seed.sql`: fixed ids and dates. No snapshot tables: `/reset` copies every table into schema `sims_seed`.
   `verify.toml`: the tables and columns **not** compared (the activity log, timestamps the backend sets) and where the activity log is. Everything else is compared.
3. `backend/app/main.py`: the routes. Every write logs an activity row; errors name the valid values.
4. `mcp/server.py`: 3–6 tools through the backend API, documented like an API reference.
   Every tool is `@mcp.tool()` then `@infra_guarded`, and every backend request goes through `_call`, so our failures are marked `_meta["sims/infra"]` and the runner labels the attempt INFRA. Keep the infra block as it is.
5. `docker compose up -d --build`, then `cd frontend && npm install && npm run gen:api` (writes `src/api/schema.ts`), then write `src/App.tsx`.
6. `tests/`: backend, MCP and control tests (copy them from `envs/todo/tests`), including `test_mcp_infra.py` (the infra marking, no stack needed) and the `tools/list` snapshot test (`SIMS_UPDATE_SNAPSHOTS=1` writes the first snapshot).
7. `tasks/<app>/001/`:
   - `task.md`;
   - `verifier.py`: `verify(world)` works out the targets from `world.seed(...)` and must `return world.check([...expected changes...])` (`Change`, `Created`, `Deleted` from `sims.verify`). Shared code fails anything else that changed; the control service refuses any other return value;
   - `gates.json`: correct cases and near misses. `uv run pytest tests/test_task_gates.py` runs them (and checks that the start state fails).
8. Choose host ports for the env's own stack that don't clash with other environments. Stacks started by `uv run foundry stack up <app> -n N` get free ports from Docker; `uv run foundry stack ls` shows them.
