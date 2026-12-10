-- World w000, hand-written. Fixed ids and dates. A new database loads it, and so does a reset
-- without a world (control's POST /reset {"world": "wNNN"} loads another file of this folder).
-- The control service snapshots the result at every /reset.

INSERT INTO sims_world (name, now) VALUES ('w000', '2026-12-03 10:00');

-- INSERT INTO items (...) VALUES ...;

-- If a table uses a serial id, end with: SELECT setval('items_id_seq', (SELECT max(id) FROM items));
