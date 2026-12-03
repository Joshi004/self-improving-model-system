-- Base seed. "Today" for this world is SIMS_TODAY = 2026-12-03.
-- Fixed ids and dates so every attempt starts from exactly the same state.
--
-- Overdue = not done and due_date < today. In this seed:
--   Home:    5, 6 overdue and open; 7 overdue but already done; 8 due today (not overdue)
--   Work:    1 overdue and open
--   Errands: 11 overdue and open

INSERT INTO lists (id, name) VALUES
    (1, 'Work'),
    (2, 'Home'),
    (3, 'Errands');

INSERT INTO tasks (id, list_id, title, notes, due_date, priority, done, completed_at, created_at, updated_at) VALUES
    (1,  1, 'Send Q4 report to finance',    'Numbers are in the shared sheet.', '2026-11-30', 'high',   false, NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (2,  1, 'Prepare slides for Monday sync', '',                               '2026-12-07', 'medium', false, NULL, '2026-11-25 10:00+00', '2026-11-25 10:00+00'),
    (3,  1, 'Review Ana''s pull request',   '',                                 '2026-12-02', 'medium', true,  '2026-12-02 16:00+00', '2026-11-28 11:00+00', '2026-12-02 16:00+00'),
    (4,  1, 'Update team wiki',             '',                                 NULL,         'low',    false, NULL, '2026-11-10 08:00+00', '2026-11-10 08:00+00'),
    (5,  2, 'Pay electricity bill',         'Account number is on the last bill.', '2026-11-28', 'high', false, NULL, '2026-11-15 19:00+00', '2026-11-15 19:00+00'),
    (6,  2, 'Fix leaking kitchen tap',      'Washer size 1/2 inch.',            '2026-12-01', 'medium', false, NULL, '2026-11-22 20:00+00', '2026-11-22 20:00+00'),
    (7,  2, 'Replace smoke alarm battery',  '',                                 '2026-11-20', 'high',   true,  '2026-11-19 18:00+00', '2026-11-12 18:00+00', '2026-11-19 18:00+00'),
    (8,  2, 'Water the plants',             '',                                 '2026-12-03', 'low',    false, NULL, '2026-11-30 08:00+00', '2026-11-30 08:00+00'),
    (9,  2, 'Book chimney cleaning',        '',                                 '2026-12-15', 'low',    false, NULL, '2026-11-26 21:00+00', '2026-11-26 21:00+00'),
    (10, 2, 'Sort winter clothes',          '',                                 NULL,         'low',    false, NULL, '2026-11-05 17:00+00', '2026-11-05 17:00+00'),
    (11, 3, 'Pick up dry cleaning',         'Ticket 4471.',                     '2026-11-29', 'medium', false, NULL, '2026-11-24 12:00+00', '2026-11-24 12:00+00'),
    (12, 3, 'Buy birthday gift for Sam',    'Budget 50.',                       '2026-12-10', 'high',   false, NULL, '2026-11-27 13:00+00', '2026-11-27 13:00+00'),
    (13, 3, 'Return library books',         '',                                 '2026-12-02', 'low',    true,  '2026-12-01 15:00+00', '2026-11-18 14:00+00', '2026-12-01 15:00+00'),
    (14, 3, 'Renew car insurance',          '',                                 '2026-12-20', 'high',   false, NULL, '2026-11-21 09:30+00', '2026-11-21 09:30+00'),
    (15, 3, 'Get passport photos',          '',                                 NULL,         'medium', false, NULL, '2026-11-08 10:00+00', '2026-11-08 10:00+00');

SELECT setval('tasks_id_seq', (SELECT max(id) FROM tasks));

INSERT INTO seed_tasks SELECT * FROM tasks;
