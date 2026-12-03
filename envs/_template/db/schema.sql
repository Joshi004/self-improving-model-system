-- APP's world state. Conventions every environment keeps:
--   * an `activity` table: one row per change, with its actor (agent / ui / api);
--   * `seed_<table>` copies of the tables a verifier compares ("nothing else changed"),
--     filled at the end of seed.sql;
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
-- CREATE TABLE seed_items (LIKE items);
