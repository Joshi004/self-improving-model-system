-- World w000, hand-written. Its clock: Thursday 2026-12-03 10:00 (sims_world). Until 3.4b, control
-- still reads "today" from SIMS_TODAY, which must say the same date (a test checks it).
-- Fixed ids and dates so every attempt starts from exactly the same state.
--
-- Overdue = not done and due_date < today. In this world:
--   Home:    5, 6 overdue and open; 7 overdue but already done; 8 due today (not overdue)
--   Work:    1 overdue and open
--   Errands: 11 overdue and open
-- todo/001's answer is tasks 5 and 6. The rows for the other to-do tasks (docs/implementation/phase-3.md,
-- Appendix A) keep it so: tasks 16-18 are due tomorrow, so none is overdue.

INSERT INTO sims_world (name, now) VALUES ('w000', '2026-12-03 10:00');

INSERT INTO lists (id, name) VALUES
    (1, 'Work'),
    (2, 'Home'),
    (3, 'Errands');

INSERT INTO tasks (id, list_id, title, notes, due_date, priority, done, tags, remind_at, completed_at, created_at, updated_at) VALUES
    (1,  1, 'Send Q4 report to finance',    'Numbers are in the shared sheet.', '2026-11-30', 'high',   false, '{finance,urgent}', NULL,               NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (2,  1, 'Prepare slides for Monday sync', '',                               '2026-12-07', 'medium', false, '{meeting}',        NULL,               NULL, '2026-11-25 10:00+00', '2026-11-25 10:00+00'),
    (3,  1, 'Review Ana''s pull request',   '',                                 '2026-12-02', 'medium', true,  '{urgent}',         NULL,               '2026-12-02 16:00+00', '2026-11-28 11:00+00', '2026-12-02 16:00+00'),
    (4,  1, 'Update team wiki',             '',                                 NULL,         'low',    false, '{}',               NULL,               NULL, '2026-11-10 08:00+00', '2026-11-10 08:00+00'),
    (5,  2, 'Pay electricity bill',         'Account number is on the last bill.', '2026-11-28', 'high', false, '{bills}',         '2026-11-28 09:00', NULL, '2026-11-15 19:00+00', '2026-11-15 19:00+00'),
    (6,  2, 'Fix leaking kitchen tap',      'Washer size 1/2 inch.',            '2026-12-01', 'medium', false, '{repair}',         NULL,               NULL, '2026-11-22 20:00+00', '2026-11-22 20:00+00'),
    (7,  2, 'Replace smoke alarm battery',  '',                                 '2026-11-20', 'high',   true,  '{safety,urgent}',  NULL,               '2026-11-19 18:00+00', '2026-11-12 18:00+00', '2026-11-19 18:00+00'),
    (8,  2, 'Water the plants',             '',                                 '2026-12-03', 'low',    false, '{}',               NULL,               NULL, '2026-11-30 08:00+00', '2026-11-30 08:00+00'),
    (9,  2, 'Book chimney cleaning',        '',                                 '2026-12-15', 'low',    false, '{phone,repair}',   NULL,               NULL, '2026-11-26 21:00+00', '2026-11-26 21:00+00'),
    (10, 2, 'Sort winter clothes',          '',                                 NULL,         'low',    false, '{}',               NULL,               NULL, '2026-11-05 17:00+00', '2026-11-05 17:00+00'),
    (11, 3, 'Pick up dry cleaning',         'Ticket 4471. Two shirts and a coat.', '2026-11-29', 'medium', false, '{}',            NULL,               NULL, '2026-11-24 12:00+00', '2026-11-24 12:00+00'),
    (12, 3, 'Buy birthday gift for Sam',    'Budget 50.',                       '2026-12-10', 'high',   false, '{shopping}',       '2026-12-09 18:00', NULL, '2026-11-27 13:00+00', '2026-11-27 13:00+00'),
    (13, 3, 'Return library books',         '',                                 '2026-12-02', 'low',    true,  '{}',               NULL,               '2026-12-01 15:00+00', '2026-11-18 14:00+00', '2026-12-01 15:00+00'),
    (14, 3, 'Renew car insurance',          '',                                 '2026-12-20', 'high',   false, '{bills,urgent}',   '2026-12-18 09:00', NULL, '2026-11-21 09:30+00', '2026-11-21 09:30+00'),
    (15, 3, 'Get passport photos',          '',                                 NULL,         'medium', false, '{}',               NULL,               NULL, '2026-11-08 10:00+00', '2026-11-08 10:00+00'),
    (16, 1, 'Call the bank about the new card', '',                             '2026-12-04', 'medium', false, '{}',               '2026-12-04 17:00', NULL, '2026-12-01 09:00+00', '2026-12-01 09:00+00'),
    (17, 3, 'Pick up the repaired bike',    '',                                 '2026-12-04', 'medium', true,  '{}',               NULL,               '2026-12-02 15:00+00', '2026-11-29 11:00+00', '2026-12-02 15:00+00'),
    (18, 2, 'Take the bins out',            '',                                 '2026-12-04', 'low',    false, '{}',               NULL,               NULL, '2026-12-02 19:00+00', '2026-12-02 19:00+00');

INSERT INTO subtasks (id, task_id, title, done) VALUES
    (1,  2,  'Collect last week''s numbers',          true),
    (2,  2,  'Draft the outline',                     true),
    (3,  2,  'Rehearse once',                         false),
    (4,  7,  'Buy 9V batteries',                      true),
    (5,  13, 'Find the library card',                 true),
    (6,  13, 'Collect the books from the kids'' room', true),
    (7,  14, 'Get three quotes',                      true),
    (8,  14, 'Compare prices',                        false),
    (9,  15, 'Find a photo booth',                    true),
    (10, 15, 'Bring the old passport',                true);

-- A new row must not collide with a seeded id.
SELECT setval('tasks_id_seq', (SELECT max(id) FROM tasks));
SELECT setval('subtasks_id_seq', (SELECT max(id) FROM subtasks));
