-- APP's world state. Conventions every environment keeps:
--   * an `activity` table: one row per change, with its actor (agent / ui / api);
--   * every compared table has a single-column primary key (verifiers match rows by it);
--   * no snapshot tables: the control service copies every table into schema sims_seed at
--     each /reset, and verifiers compare against that;
--   * fixed ids and dates in seed.sql, and "today" from SIMS_TODAY.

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
