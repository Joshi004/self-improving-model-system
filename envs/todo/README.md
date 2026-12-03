# To-do environment

The first SIMS environment, and the template for later ones (`envs/_template`). One Docker Compose project: the world state is Postgres, the agent reaches it only through the MCP server, and the orchestrator resets and verifies through the hidden control door.

```bash
cp .env.example .env          # then set SIMS_CONTROL_TOKEN to a random value
docker compose up -d --build
uv run pytest envs/todo/tests # from the SIMS root: 26 checks (backend, MCP, control, verifier gates)
```

| Service | Host port | For | What it is |
|---|---|---|---|
| frontend | 3100 | people watching | React UI (nginx). Polls every second, highlights changed rows, shows the activity log. |
| backend | 8180 | debugging | FastAPI. The only writer of the database; logs every change with its actor. `/docs` has the API. |
| mcp | 8100 | **the agent** | MCP server at `/mcp`: `list_tasks`, `create_task`, `update_task`, `complete_task`, `delete_task`. |
| control | 9100 | **the orchestrator only** | `GET /health`; `POST /reset` and `POST /verify {"task":"todo/001"}` with `Authorization: Bearer $SIMS_CONTROL_TOKEN`. |
| db | none | internal | Postgres 16. `db/schema.sql`, `db/seed.sql` (today = `SIMS_TODAY` = 2026-12-03). |

All host ports listen on 127.0.0.1 only and can be changed in `.env`.

- **Reset:** `POST /reset` (under a second), or `docker compose down -v && docker compose up -d` (a full rebuild of the database).
- **Inspect the MCP door by hand:** `npx @modelcontextprotocol/inspector`, transport "Streamable HTTP", URL `http://localhost:8100/mcp`.
- **Run an agent on it:** `experiments/02-todo-mcp.ts` (the runner bridge; see `docs/03`).
- **Regenerate the UI's API types** after a backend change: `cd frontend && npm run gen:api`.
