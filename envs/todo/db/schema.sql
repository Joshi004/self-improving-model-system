-- The to-do app's world state. The agent changes it only through the backend API
-- (via the MCP server); the control service reads it to verify, and resets it.
--
-- Every table needs a single-column primary key: verifiers compare each one, row by row, with the
-- world's start (src/sims/verify, take_snapshot).
--
-- Times in the world (sims_world.now, tasks.remind_at) are the world's local time, without a time
-- zone: one zone per world. The timestamptz columns are bookkeeping in real time, and no tool shows them.

-- The world itself: its name and its "now". One row; the backend and the runner's stamp read it.
CREATE TABLE sims_world (
    name text PRIMARY KEY CHECK (name ~ '^w[0-9]{3}$'),
    now  timestamp(0) NOT NULL
);
CREATE UNIQUE INDEX sims_world_one_row ON sims_world ((true));

CREATE TABLE lists (
    id   integer PRIMARY KEY,
    name text NOT NULL UNIQUE
);

-- Tags are kept lowercase, unique and sorted, so two tasks with the same tags hold equal arrays and
-- a verifier can expect an exact value. The backend normalises; this check catches a world file
-- (hand-written or generated) that doesn't.
-- Sorted by byte order (collation "C"), as Python's sorted() does.
CREATE FUNCTION tags_are_normal(tags text[]) RETURNS boolean
LANGUAGE sql IMMUTABLE AS $$
    SELECT cardinality(tags) <= 10
       AND array_position(tags, NULL) IS NULL
       AND NOT EXISTS (SELECT 1 FROM unnest(tags) AS t WHERE t !~ '^[a-z0-9][a-z0-9-]{0,29}$')
       AND tags = coalesce(
           (SELECT array_agg(u ORDER BY u COLLATE "C") FROM (SELECT DISTINCT u FROM unnest(tags) AS u) AS d),
           '{}')
$$;

CREATE TABLE tasks (
    id           serial PRIMARY KEY,
    list_id      integer NOT NULL REFERENCES lists (id),
    title        text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    notes        text NOT NULL DEFAULT '',
    due_date     date,
    priority     text NOT NULL DEFAULT 'medium' CHECK (priority IN ('low', 'medium', 'high')),
    done         boolean NOT NULL DEFAULT false,
    tags         text[] NOT NULL DEFAULT '{}' CHECK (tags_are_normal(tags)),
    remind_at    timestamp(0),
    completed_at timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now()
);

-- A task's checklist. Deleted with its task; completing or reopening the task leaves it alone.
CREATE TABLE subtasks (
    id      serial PRIMARY KEY,
    task_id integer NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    title   text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
    done    boolean NOT NULL DEFAULT false
);
CREATE INDEX subtasks_task_id ON subtasks (task_id);

-- Every change, by whom. The UI shows it live; verifiers read which rows were written (row_table,
-- row_id; envs/todo/verify.toml) to warn about rows changed and changed back.
CREATE TABLE activity (
    id        bigserial PRIMARY KEY,
    at        timestamptz NOT NULL DEFAULT now(),
    actor     text NOT NULL CHECK (actor IN ('agent', 'ui', 'api')),
    action    text NOT NULL CHECK (action IN ('create', 'update', 'complete', 'reopen', 'delete')),
    row_table text NOT NULL CHECK (row_table IN ('tasks', 'subtasks')),
    row_id    integer NOT NULL,
    task_id   integer NOT NULL,  -- the task the row belongs to (itself, for a task), for the page
    before    jsonb,
    after     jsonb
);

-- The seed snapshot verifiers compare against is not defined here: the control service copies
-- every table into schema sims_seed at each /reset (src/sims/verify, take_snapshot).
