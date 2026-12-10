-- World w001, hand-written for 3.4b (the world mechanics): w000 moved, so its effect on todo/001 is
-- known. 3.4c's generator writes w001-w049 and replaces this file.
-- Its clock: Monday 2027-03-15 18:30 (sims_world).
--
-- Made from w000: task and subtask ids + 100 (the lists keep 1-3: the tools name them); every date
-- and timestamp + 101 days, and the clock + 102 days. So every date sits one day earlier against
-- "today" than in w000:
--   Home:    105, 106 overdue and open; 107 overdue but done; 108 due yesterday, so overdue too;
--            118 due today (not overdue)
--   Work:    101 overdue and open; 116 due today
--   Errands: 111 overdue and open; 117 due today, already done
-- todo/001's answer is tasks 105, 106 and 108 (w000's is 5 and 6): a verifier still on w000's date
-- would judge it wrongly.

INSERT INTO sims_world (name, now) VALUES ('w001', '2027-03-15 18:30');

INSERT INTO lists (id, name) VALUES
    (1, 'Work'),
    (2, 'Home'),
    (3, 'Errands');

INSERT INTO tasks (id, list_id, title, notes, due_date, priority, done, tags, remind_at, completed_at, created_at, updated_at) VALUES
    (101, 1, 'Send Q4 report to finance',    'Numbers are in the shared sheet.', '2027-03-11', 'high',   false, '{finance,urgent}', NULL,               NULL, '2027-03-01 09:00+00', '2027-03-01 09:00+00'),
    (102, 1, 'Prepare slides for Monday sync', '',                               '2027-03-18', 'medium', false, '{meeting}',        NULL,               NULL, '2027-03-06 10:00+00', '2027-03-06 10:00+00'),
    (103, 1, 'Review Ana''s pull request',   '',                                 '2027-03-13', 'medium', true,  '{urgent}',         NULL,               '2027-03-13 16:00+00', '2027-03-09 11:00+00', '2027-03-13 16:00+00'),
    (104, 1, 'Update team wiki',             '',                                 NULL,         'low',    false, '{}',               NULL,               NULL, '2027-02-19 08:00+00', '2027-02-19 08:00+00'),
    (105, 2, 'Pay electricity bill',         'Account number is on the last bill.', '2027-03-09', 'high', false, '{bills}',         '2027-03-09 09:00', NULL, '2027-02-24 19:00+00', '2027-02-24 19:00+00'),
    (106, 2, 'Fix leaking kitchen tap',      'Washer size 1/2 inch.',            '2027-03-12', 'medium', false, '{repair}',         NULL,               NULL, '2027-03-03 20:00+00', '2027-03-03 20:00+00'),
    (107, 2, 'Replace smoke alarm battery',  '',                                 '2027-03-01', 'high',   true,  '{safety,urgent}',  NULL,               '2027-02-28 18:00+00', '2027-02-21 18:00+00', '2027-02-28 18:00+00'),
    (108, 2, 'Water the plants',             '',                                 '2027-03-14', 'low',    false, '{}',               NULL,               NULL, '2027-03-11 08:00+00', '2027-03-11 08:00+00'),
    (109, 2, 'Book chimney cleaning',        '',                                 '2027-03-26', 'low',    false, '{phone,repair}',   NULL,               NULL, '2027-03-07 21:00+00', '2027-03-07 21:00+00'),
    (110, 2, 'Sort winter clothes',          '',                                 NULL,         'low',    false, '{}',               NULL,               NULL, '2027-02-14 17:00+00', '2027-02-14 17:00+00'),
    (111, 3, 'Pick up dry cleaning',         'Ticket 4471. Two shirts and a coat.', '2027-03-10', 'medium', false, '{}',            NULL,               NULL, '2027-03-05 12:00+00', '2027-03-05 12:00+00'),
    (112, 3, 'Buy birthday gift for Sam',    'Budget 50.',                       '2027-03-21', 'high',   false, '{shopping}',       '2027-03-20 18:00', NULL, '2027-03-08 13:00+00', '2027-03-08 13:00+00'),
    (113, 3, 'Return library books',         '',                                 '2027-03-13', 'low',    true,  '{}',               NULL,               '2027-03-12 15:00+00', '2027-02-27 14:00+00', '2027-03-12 15:00+00'),
    (114, 3, 'Renew car insurance',          '',                                 '2027-03-31', 'high',   false, '{bills,urgent}',   '2027-03-29 09:00', NULL, '2027-03-02 09:30+00', '2027-03-02 09:30+00'),
    (115, 3, 'Get passport photos',          '',                                 NULL,         'medium', false, '{}',               NULL,               NULL, '2027-02-17 10:00+00', '2027-02-17 10:00+00'),
    (116, 1, 'Call the bank about the new card', '',                             '2027-03-15', 'medium', false, '{}',               '2027-03-15 17:00', NULL, '2027-03-12 09:00+00', '2027-03-12 09:00+00'),
    (117, 3, 'Pick up the repaired bike',    '',                                 '2027-03-15', 'medium', true,  '{}',               NULL,               '2027-03-13 15:00+00', '2027-03-10 11:00+00', '2027-03-13 15:00+00'),
    (118, 2, 'Take the bins out',            '',                                 '2027-03-15', 'low',    false, '{}',               NULL,               NULL, '2027-03-13 19:00+00', '2027-03-13 19:00+00');

INSERT INTO subtasks (id, task_id, title, done) VALUES
    (101, 102, 'Collect last week''s numbers',          true),
    (102, 102, 'Draft the outline',                     true),
    (103, 102, 'Rehearse once',                         false),
    (104, 107, 'Buy 9V batteries',                      true),
    (105, 113, 'Find the library card',                 true),
    (106, 113, 'Collect the books from the kids'' room', true),
    (107, 114, 'Get three quotes',                      true),
    (108, 114, 'Compare prices',                        false),
    (109, 115, 'Find a photo booth',                    true),
    (110, 115, 'Bring the old passport',                true);

-- A new row must not collide with a seeded id.
SELECT setval('tasks_id_seq', (SELECT max(id) FROM tasks));
SELECT setval('subtasks_id_seq', (SELECT max(id) FROM subtasks));
