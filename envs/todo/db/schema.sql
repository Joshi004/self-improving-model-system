-- The to-do app's world state. The agent changes it only through the backend API
-- (via the MCP server); the control service reads it to verify, and resets it.

CREATE TABLE lists (
    id   integer PRIMARY KEY,
    name text NOT NULL UNIQUE
);

CREATE TABLE tasks (
    id           serial PRIMARY KEY,
    list_id      integer NOT NULL REFERENCES lists (id),
    title        text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    notes        text NOT NULL DEFAULT '',
    due_date     date,
    priority     text NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    done         boolean NOT NULL DEFAULT false,
    completed_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- Every change, by whom. The UI shows it live; trajectories can cross-check against it.
CREATE TABLE activity (
    id      bigserial PRIMARY KEY,
    at      timestamptz NOT NULL DEFAULT now(),
    actor   text NOT NULL CHECK (actor IN ('agent', 'ui', 'api')),
    action  text NOT NULL CHECK (action IN ('create', 'update', 'complete', 'reopen', 'delete')),
    task_id integer NOT NULL,
    before  jsonb,
    after   jsonb
);

-- The seed snapshot verifiers compare against is not defined here: the control service copies
-- every table into schema sims_seed at each /reset (src/sims/verify, take_snapshot).
