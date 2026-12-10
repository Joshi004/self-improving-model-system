-- APP's world state. Conventions every environment keeps:
--   * an `activity` table: one row per change, with its actor (agent / ui / api);
--   * every compared table has a single-column primary key (verifiers match rows by it);
--   * no snapshot tables: the control service copies every table into schema sims_seed at
--     each /reset, and verifiers compare against that;
--   * the world's clock in `sims_world` (below): the backend's /meta/today, the stamp on the
--     model's turn and the verifier all read it;
--   * worlds are files, worlds/wNNN.sql, with fixed ids and dates (w000 is hand-written).
--
-- Times in the world (sims_world.now and any other world time) are the world's local time, without
-- a time zone: one zone per world.

-- The world itself: its name and its "now". One row; the backend and the runner's stamp read it.
CREATE TABLE sims_world (
    name text PRIMARY KEY CHECK (name ~ '^w[0-9]{3}$'),
    now  timestamp(0) NOT NULL
);
CREATE UNIQUE INDEX sims_world_one_row ON sims_world ((true));

CREATE TABLE activity (
    id      bigserial PRIMARY KEY,
    at      timestamptz NOT NULL DEFAULT now(),
    actor   text NOT NULL CHECK (actor IN ('agent', 'ui', 'api')),
    action  text NOT NULL,
    item_id integer NOT NULL,
    before  jsonb,
    after   jsonb
);

-- CREATE TABLE items (...);
