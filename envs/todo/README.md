# To-do environment

The first SIMS environment, and the template for later ones (`envs/_template`). One Docker Compose project: the world state is Postgres, the agent reaches it only through the MCP server, and the orchestrator resets and verifies through the hidden control door.

```bash
cp .env.example .env          # then set SIMS_CONTROL_TOKEN to a random value
docker compose up -d --build
uv run pytest envs/todo/tests # from the SIMS root: backend, MCP, control
```

After a change to `db/schema.sql` or `worlds/w000.sql`, run `docker compose down -v` first: Postgres loads them only
into an empty volume, so a running stack keeps the old schema. Foundry's pool stacks do this themselves when they
restart. Other worlds need no restart: a reset reads the world's file each time.

| Service | Host port | For | What it is |
|---|---|---|---|
| frontend | 3100 | people watching | React UI (nginx). Polls every second, highlights changed rows, shows the activity log. |
| backend | 8180 | debugging | FastAPI. The only writer of the database; logs every change with its actor. `/docs` has the API. |
| mcp | 8100 | **the agent** | MCP server at `/mcp`: the 14 tools below. |
| control | 9100 | **the orchestrator only** | `GET /health`; `POST /reset {"world":"w007"}` (no body: w000) and `POST /verify {"task":"todo/001"}` with `Authorization: Bearer $SIMS_CONTROL_TOKEN`. |
| db | none | internal | Postgres 16. `db/schema.sql`; a new database loads world w000 (`worlds/w000.sql`: Thursday 2026-12-03 10:00). |

All host ports listen on 127.0.0.1 only and can be changed in `.env`.

Two networks: `app` holds every service; `agent` holds only `mcp` and, during an attempt, Foundry's runner
container (`foundry/runner/compose.yaml`), so the agent reaches the app only through MCP. The runner sends Host
`mcp:8000`, which `mcp/server.py` allows. A stack started before the networks existed is refused by
`foundry run`: `docker compose up -d` recreates it.

## The world

A world is one start state: every row a reset loads, with its own date and time. Each is a file,
`worlds/wNNN.sql`, that fills every table and ends by moving the id sequences past its rows (`setval`).
`w000` is hand-written (today's seed). `w001`–`w049` are generated, and committed:

```bash
uv run python envs/todo/worlds/generate.py           # writes w001-w049, prints what they hold for each task
uv run python envs/todo/worlds/generate.py --check   # writes nothing; exit 1 if a file would change
uv run foundry reset todo --world w007               # load one on the env's own stack, to look at it
```

- **Never edit a generated world by hand.** Change `worlds/generate.py` or the word lists in `worlds/words/`
  (reviewed by the owner) and run it again. `tests/test_worlds.py` checks that every file is what the
  generator writes, byte for byte, and needs no stack.
- **What varies per world:** the date (2026–2027, each weekday 7 times) and time (07:00–21:00), ids, how many
  tasks each list has (12–24; 30–40 in every third world), titles, notes, due dates (from the world's today),
  done, priority, tags, subtasks and reminders. The lists stay Work, Home and Errands.
- **What the to-do tasks need is placed on purpose** in most worlds (the birthday gift, the dry-cleaning ticket,
  the library books, overdue tasks in several lists, ...); traps such as "due today" or "overdue but done" are
  left partly to chance, as in real use. The generator prints the count of each over the 49 worlds, and
  `tests/test_worlds.py` holds the minimums.
- **The same everywhere:** every choice is a sha256 of the world's number and what is being chosen, not Python's
  `random`, so no Python version or machine changes a world. How it works: `worlds/generate.py`'s docstring.

- **`sims_world`:** the world's name and its local date and time (`now`), one row. It is the world's only clock:
  `/meta/today` returns `{today, now, world}` from it, Foundry stamps the model's turn with it, and control hands
  it to the verifier (`world.today`, `world.clock`).
- **`tasks`:** in Work, Home or Errands (fixed: the tools name them). Each has a title, notes, a due date, a
  priority, done, `tags` (lowercase, unique and sorted, at most 10) and `remind_at` (a reminder, world-local time).
  `created_at`, `updated_at` and `completed_at` are real-time bookkeeping: no tool shows them.
- **`subtasks`:** a task's checklist (title, done), deleted with its task (`ON DELETE CASCADE`). Completing or
  reopening a task leaves them alone.
- **`activity`:** every write, by whom, naming the table and row it wrote (`row_table`, `row_id`).

## The tools (frozen)

The model reaches the app only through these. **Changing the tools is an env change, made only with the owner's
OK** (D9): `tests/tools_list.snapshot.json` shows every change, and a later task pipeline never adds a tool. A task
offers the model only the tools its `task.yaml` allows; the runner's bridge drops the others.

| Tool | What it does |
|---|---|
| `list_tasks` | Tasks, filtered by list, done, due before a date, priority or tag; with today's date and the local time. Shows notes, tags, the reminder and a subtask count when a task has them. |
| `get_task` | Everything about one task, its subtasks with their ids included. |
| `create_task` | A new open task, with optional due date, priority, notes, tags and reminder. |
| `update_task` | Change title, list, due date, priority, notes or reminder (an empty string clears a date or reminder). |
| `complete_task`, `reopen_task` | Mark a task done or not done; its subtasks are left alone. |
| `delete_task` | Delete a task and its subtasks. |
| `add_tags`, `remove_tags` | Add or remove tags; removing a tag the task doesn't have is an error naming its tags. |
| `add_subtask` | Add a checklist step to a task. |
| `complete_subtask`, `reopen_subtask` | Tick or untick a step; its task is left alone. |
| `rename_subtask`, `delete_subtask` | Change a step's title, or delete it. |

## Working with it

- **Reset:** `POST /reset` loads w000, and `POST /reset {"world": "w001"}` another world (under a second; the reply
  names the world and its `now`). From `SIMS/`, `uv run foundry reset todo --world w001` does the same without the
  token, on the env's own stack or with `--stack todo-s2` a copy, and prints the world's clock and the page.
  `docker compose down -v && docker compose up -d` rebuilds the database from scratch, as w000.
- **Inspect the MCP door by hand:** `npx @modelcontextprotocol/inspector`, transport "Streamable HTTP", URL `http://localhost:8100/mcp`.
- **Run an agent on it:** `uv run foundry run todo/001 [--world w001]` from `SIMS/`: the runner in its container on the agent
  network, or with `--host` on this machine (the runner's bridge is `foundry/runner/bridge.ts`; see `docs/00` §4). Each attempt ends `PASS`, `FAIL` or `INFRA` (exit 0 / 2 / 3) and
  writes `runs/<attempt>/events.jsonl` (everything, in order) and `attempt.json` (a summary).
  `INFRA` means the env or runner failed (health before/after, a transport error, or a tool result the MCP server
  marked `_meta["sims/infra"]`); the reasons say which. Never use an `INFRA` attempt as data.
- **Regenerate the UI's API types** after a backend change: `cd frontend && npm run gen:api`.
- **The page** (http://127.0.0.1:3100) does everything the tools can. Its changes are logged with actor `ui`.
  - **Top bar:** the world's date and time, and **New task**, a dialog with every field.
  - **Left:** the lists.
  - **Middle:** a filter bar (status, priority, tag) above the tasks. A row is read only, apart from its checkbox;
    clicking it opens the task's details panel, which edits the task's fields (Save changes), its tags and its
    subtasks, and can delete it.
  - **Right:** the live activity log.
