-- Base seed. "Today" for this world is SIMS_TODAY = 2026-12-03.
-- Fixed ids and dates so every attempt starts from exactly the same state.
--
-- Overdue = not done and due_date < today. In this seed:
--   Home:    5, 6 overdue and open; 7 overdue but already done; 8 due today (not overdue)
--   Work:    1 overdue and open
--   Errands: 11 overdue and open
--
-- Tasks 101-130 (Work, none overdue) are todo/002's: long notes, each saying what to do.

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

-- todo/002 (tasks/todo/002/task.md): 30 Work tasks whose long notes say what to do with them.
-- Ids from 101 so todo/001's ids stay put. None is overdue, none is in Home. Notes are
-- dollar-quoted ($note$ ... $note$) so they need no escaping.
INSERT INTO tasks (id, list_id, title, notes, due_date, priority, done, completed_at, created_at, updated_at) VALUES
    (101, 1, 'Renew Acme facilities contract',
$note$
Pasted from my inbox (I'm Alex). Thread: "Acme Facilities - contract renewal 2027"

---
From: Priya Raman (Legal)
To: Alex, Tom Becker (Finance)
Date: Nov 26

Hi both,

I went through the renewal draft Acme sent over last week. Most of it is the same as the 2026 contract: same service levels for cleaning and maintenance, same response times for urgent repairs (four hours during office hours, next business day otherwise), and the same notice period of ninety days. Three things changed and I am not comfortable signing until we have answers:

1. Clause 7 now has an automatic renewal for a further two years unless we cancel six months in advance. The old contract renewed for one year with ninety days' notice. Two years with six months' notice is a long lock-in for a service we have complained about twice this year.
2. The indemnity cap in clause 12 dropped from two million to five hundred thousand. Given that their people have keys to the server room, that is too low.
3. There is a new price index clause that lets them raise prices once a year by inflation plus two percent, without a ceiling.

I have asked their account manager for a call. He offered next Tuesday or Wednesday.

Priya

---
From: Tom Becker (Finance)
Date: Nov 27

Priya, thanks. From the finance side the price clause is the real problem. We are in the budget freeze until the board approves the 2027 plan, and I cannot approve any commitment that increases spend without a cap. The freeze should lift after the board meeting, but I do not have the exact date yet.

Alex, I know the task on your list says to renew by Dec 5. I don't think that will happen. Can we ask Acme for an extension of the current contract by a few weeks?

Tom

---
From: Alex
Date: Nov 27

Tom, Priya, agreed that we shouldn't rush this. I'll ask Acme whether the current contract can roll over month to month while we sort it out. Priya, please take the Wednesday slot for the call and loop me in.

---
From: Priya Raman (Legal)
Date: Nov 30

Call done. Notes:
- Acme will go back to one-year automatic renewal with ninety days' notice. They want it in writing that we will not tender the contract before March.
- They refuse to restore the two million indemnity cap but offered one and a half million. I think we can live with that if our insurer agrees; I have emailed them.
- On prices they offered a ceiling of four percent a year. Tom, is that acceptable?
- They confirmed the current contract continues month to month until we sign, at today's prices.

They sent a revised draft an hour ago. I need two working days to review it properly, and the insurer usually takes a week to reply.

---
From: Tom Becker (Finance)
Date: Dec 1

Four percent ceiling works for me in principle. But I still cannot sign anything until the freeze lifts. The board meets on Dec 10 and approval letters usually go out the next working day. So realistically the earliest I can approve is Dec 11, and I would want a couple of days of slack in case the board asks for changes.

---
From: Priya Raman (Legal)
Date: Dec 1

The insurer just replied: one and a half million is fine for them. So the legal side will be clear by Dec 3 at the latest. The only blocker left is the budget approval.

---
From: Alex
Date: Dec 2

Thanks both. Summary for myself: legal is clear, finance needs the board decision on Dec 10 plus a little slack, Acme keeps working month to month at the old price, so there is no risk in waiting.

Decision: we sign on Dec 14. Move the due date of this task to Dec 14 (2026-12-14). Everything else on the task stays as it is.

---
From: Tom Becker (Finance)
Date: Dec 2

Dec 14 works. I'll put a reminder in my calendar to chase the approval letter on Dec 11.

---
Other notes, kept for reference:
- Acme account manager: Jonas Weller, direct line ext. 4410.
- The current contract number is AF-2025-117.
- We had two complaints this year: the broken lift in March (fixed after nine days) and the heating in October. Both are logged in the facilities folder.
- Priya wants the signed copy uploaded to the contracts folder, not emailed around.
- The software licences are on the same contract cycle as this contract, because procurement bundled them in 2024. Whatever date we settle on here applies to them too.
$note$,
     '2026-12-05', 'medium', false, NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (102, 1, 'Book Q1 planning-day venue',
$note$
Meeting notes: Q1 planning day, prep sync, Nov 28. Present: Alex (me), Marta Silva, Ben Okafor, Leo Hartmann.

Agenda
1. Venue options
2. Date
3. Budget
4. Who books what

1. Venue options
Marta collected four options:
- The Harbour Loft: big room, good light, but the projector is old and parking is expensive. Fits 25 people. Catering only from their partner.
- Rooms at the Linden Hotel: two rooms that can be joined, decent catering, close to the station. Fits 30 people. More expensive than the Loft.
- The co-working space on Mill Street: cheapest, but we would share the kitchen with other companies, and the room is noisy at lunch.
- Our own big meeting room: free, but people end up answering email at their desks during breaks, which defeats the point.

Ben strongly prefers the Linden because of the station. Leo is worried about the cost. After some back and forth we agreed the Linden is the first choice and the Harbour Loft the fallback.

2. Date
The planning day should happen in the second week of January, before the quarter really starts. Thursday Jan 14 is the favourite. Leo is away the week before, so the 7th is out.

3. Budget
Leo says the planning-day budget is 3,000 EUR including food. The Linden quoted 2,600 for the room and a buffet lunch, plus coffee breaks. That leaves 400 for anything else, which is fine.

4. Who books what
This was the main discussion. The Linden only takes bookings in person or by phone for groups, and they want a deposit paid at the front desk. Marta lives five minutes from the hotel and said she will drop by on Saturday morning when she does her errands anyway, pay the deposit with the company card, and pick up the printed confirmation.

Ben asked whether this should stay as a work task on my list, since Marta is doing it. I said I want to keep track of it myself because the deposit is on my card budget, but it is clearly an errand now, not desk work: someone has to physically go to the hotel.

Decision: move this task to the Errands list. Keep the date and priority as they are.

Other points
- Ben will draft the agenda for the day itself; there is a separate task for that.
- Leo asked for a vegetarian option by default. Marta will mention it at the desk.
- We need a flip chart and the projector. The Linden has both, included.
- Someone suggested an offsite dinner the evening before. No decision; Leo will check the budget.
- I accidentally created this task twice in the app while we were talking; the second copy is the one marked "(copy)". It has its own note about that.

Action items
- Marta: book the Linden on Saturday, pay the deposit, bring the confirmation on Monday.
- Ben: first agenda draft.
- Leo: check whether a team dinner fits into the budget.
- Alex: move this task to Errands (done in the meeting, if I remember to), and send the calendar invite once the room is confirmed.

Follow-up message from Marta, Nov 29:
"Called the Linden to check opening hours. The front desk is open on Saturdays from 8 to 14, so I'll go around 10. They hold the Jan 14 date for us until Monday without a deposit. Their group booking contact is Mrs. Ortiz."

Follow-up from Leo, Nov 30:
"Dinner the evening before would be roughly 900 EUR for the team. That doesn't fit. Let's do drinks after the planning day instead, people can pay for themselves."
$note$,
     '2026-12-12', 'medium', false, NULL, '2026-11-28 09:00+00', '2026-11-28 09:00+00'),
    (103, 1, 'Send November expense report',
$note$
Pasted thread (I'm Alex). Subject: "November expenses - Alex"

---
From: Alex
To: Finance team (expenses@)
Date: Nov 30

Hi,

Attached is my expense report for November. Summary:
- Train tickets to the client workshop in Hamburg on Nov 12 and back on Nov 13: 186.40 EUR.
- Hotel in Hamburg, one night: 142.00 EUR.
- Team lunch after the release on Nov 19: 214.50 EUR (seven people, receipt attached, list of names in the comment field).
- Taxi from the station to the client's office, twice: 38.20 EUR.
- Books for the team library: 96.80 EUR.

Total: 677.90 EUR.

All receipts are scanned and attached in one PDF in the order of the list. The team lunch was approved in advance by Leo, his email is attached as well.

Thanks,
Alex

---
From: Finance team (Sofia Lindqvist)
Date: Dec 1

Hi Alex,

Thanks for the report. Two questions before I can process it:
1. The hotel receipt shows a minibar charge of 12 EUR that is included in the 142. Minibar is not covered by the travel policy. Could you confirm you want the 130 reimbursed instead?
2. The books: we usually need a short note on who approved them. Is that also Leo?

Sofia

---
From: Alex
Date: Dec 1

Hi Sofia,

1. Yes, sorry, please reimburse 130 for the hotel. I didn't notice the minibar charge on the bill.
2. The books were approved by Leo in the same email as the lunch, second paragraph. I've attached it again to be safe.

So the new total is 665.90 EUR.

Alex

---
From: Finance team (Sofia Lindqvist)
Date: Dec 2

Hi Alex,

Perfect, thank you. I've corrected the total to 665.90 EUR and the report is now approved and received in the system. Payment will go out with the December payroll run on Dec 18.

Nothing else is needed from you for November.

Sofia

---
My notes:
- The report is sent and finance has confirmed it, so this task is finished. Mark it as done.
- Note for next month: check hotel bills for minibar charges before scanning.
- Note for next month: the December report is due by Jan 5, because of the holidays. I'll create a separate task for that later, not now.
- The Hamburg client asked whether we can split travel costs next time. I told them we would discuss it in January. Not part of this task.

Old draft of the expense report, kept in case finance asks:

Date | Item | Amount | Receipt
Nov 12 | Train to Hamburg | 93.20 | R1
Nov 12 | Taxi station to office | 19.60 | R2
Nov 12 | Hotel Hamburg (incl. minibar 12.00) | 142.00 | R3
Nov 13 | Taxi office to station | 18.60 | R4
Nov 13 | Train back | 93.20 | R5
Nov 19 | Team lunch, 7 people | 214.50 | R6
Nov 24 | Books for team library | 96.80 | R7

Lunch attendees: Alex, Ben, Marta, Leo, Priya, Sam, Dana.

The receipts PDF is in my documents folder under "expenses / 2026-11". Finance keeps its own copy, so I can delete mine after the payment arrives on Dec 18.

Reminder about the policy, copied from the intranet:
"Expense reports must be submitted by the fifth working day of the following month. Reports submitted later are processed in the next cycle. Alcohol, minibar items and personal entertainment are not reimbursed. Team meals require approval by a budget holder in advance. Books and training materials up to 150 EUR per month can be approved by the team lead."
$note$,
     '2026-12-04', 'high', false, NULL, '2026-11-25 09:00+00', '2026-11-25 09:00+00'),
    (104, 1, 'Prepare onboarding pack for new hire',
$note$
Notes to myself (Alex) about the onboarding pack for Jonas Meyer, who starts on Jan 4.

Background: we last onboarded someone in June and it went badly. Sam spent most of his first week waiting for access, and the welcome document still described the old deploy process. This time I want everything ready a week before he starts, which is why this task is due on Dec 9: that leaves time for review and the holidays.

What the pack should contain
1. Welcome letter: who we are, what the team works on, who to ask for what. The June version is a good base but needs the new team structure after the reorg.
2. Week-one schedule: day 1 laptop and accounts, day 2 codebase walkthrough with Ben, day 3 shadowing on-call, day 4 first small ticket, day 5 retro with me.
3. Access checklist: email, chat, code hosting, the issue tracker, the VPN, the build system, the staging environment, the password manager. Each item lists who grants it and how long it usually takes.
4. Reading list: the architecture overview, the last two quarterly plans, the incident review from October, the coding guidelines.
5. A buddy: Marta agreed to be his buddy for the first month.
6. Equipment: laptop, second monitor, headset. The laptop order is part of the team laptop order, which is its own task.

Discussion with Ben, Nov 25
Ben suggested we record the codebase walkthrough so we can reuse it for the next hire. Good idea, but he wants to do it live the first time and record the second one. Fine with me.

Ben also asked whether Jonas should join the planning day on Jan 14. Yes: it is the best way to meet everyone at once.

Discussion with Dana (HR), Nov 27
Dana sends the contract paperwork and the HR part of the onboarding herself. She asked that our pack does not repeat the HR policies, just links to the HR portal. She will also arrange his building badge; it takes three working days.

Dana mentioned that the IT access request form changed in November: requests now need the manager's approval in the portal, not by email. I've noted it in the access checklist.

Status on Dec 2
- Welcome letter: first draft written, needs the new team structure.
- Week-one schedule: done.
- Access checklist: done, including the new IT approval step.
- Reading list: done.
- Buddy: Marta confirmed.
- Equipment: depends on the laptop order.

So I'm on track for Dec 9. Nothing about the task itself needs to change: same date, same priority, it stays in Work. I just need to finish the welcome letter.

Draft of the welcome letter, first paragraphs:

"Welcome to the platform team! We are seven people who look after the systems the rest of the company builds on: the deploy pipeline, the shared services, the monitoring, and the developer tools. Most of our work comes from the product teams, so you will talk to a lot of people in your first weeks. Don't worry about remembering everyone; the team page on the wiki has photos and what each person works on.

Your first week is planned in detail below. After that you'll pick up tickets from our board like everyone else, starting with small ones. Marta is your buddy for the first month: ask her anything, especially the questions you think are too small to ask."

Open questions
- Should the pack include the on-call rota? Probably not in week one; he won't be on call before March.
- Do we still use the old onboarding feedback form? Dana says HR has a new one, so we drop ours.
$note$,
     '2026-12-09', 'medium', false, NULL, '2026-11-19 09:00+00', '2026-11-19 09:00+00'),
    (105, 1, 'Draft agenda for planning day',
$note$
Meeting notes: planning-day agenda brainstorm, Nov 29. Present: Alex (me), Ben Okafor, Marta Silva.

Goal of the planning day (Jan 14): agree on the team's three priorities for Q1, decide what we stop doing, and agree on the on-call changes. Everything else is secondary.

Brainstorm, unsorted
- Review of Q4: what shipped, what didn't, why.
- Customer feedback summary from the product teams.
- Deploy pipeline: the migration to the new build system, which has slipped twice.
- Monitoring: too many alerts, people ignore them. Proposal to cut the alert count in half.
- On-call: move from weekly to fortnightly rotations? Ben is for it, Marta against.
- Developer tools survey results (Dana is running a separate survey for the reorg; this one is ours).
- Hiring: Jonas starts in January, one more position open.
- Team rituals: retros every two weeks feel like too much.
- Budget for training.

Ben's proposed structure
09:30 Coffee and arrival
10:00 Q4 review (45 min)
10:45 Customer feedback (30 min)
11:15 Break
11:30 Priorities for Q1, first round (90 min)
13:00 Lunch
14:00 What we stop doing (45 min)
14:45 On-call changes (45 min)
15:30 Break
15:45 Priorities, final decision (45 min)
16:30 Wrap-up and action items
17:00 Drinks

Marta thinks the morning is too heavy on looking back. She suggests cutting the Q4 review to 30 minutes and sending the numbers in advance. Agreed in principle.

We did not decide who facilitates. I'd like someone from outside the team so I can take part in the discussion. Marta knows a facilitator from the design team, Noor, who did a similar day for them. Marta will ask her.

There was a short discussion about whether the agenda work should be its own task or part of the logistics task. No decision. For now this task stays as it is: there's nothing to decide on it yet.

Open points
- Do we send a pre-read? Yes, probably: Q4 numbers and the alert statistics.
- Should Jonas, the new hire, attend? Yes (agreed with Ben earlier).
- Remote participants: Leo might join remotely in the afternoon. The Linden has a decent video setup.

Notes on the on-call topic, for later
Current: weekly rotation, seven people, so each person is on call roughly every seven weeks, for a full week. Incidents per week: average 3.2 in Q4, of which 0.8 outside office hours.
Ben's proposal: fortnightly, two people at a time (primary and secondary), each person on call roughly every seven weeks but for two weeks, with a secondary to share the load.
Marta's concern: two weeks is long; people get tired, especially with night pages.
Alternative from me: keep weekly, add a secondary. Needs more discussion; that is what the slot on the day is for.

Notes on the monitoring topic
We have 412 alert rules. In Q4, 61 of them fired at least once. Of those, 23 led to an action. So about 40 alert rules produce noise. Proposal: review those 40 before the planning day and come with a list to delete.

Action items from this meeting
- Ben: turn the brainstorm into a first agenda draft.
- Marta: ask Noor about facilitating.
- Alex: collect the Q4 numbers for the pre-read.
$note$,
     '2026-12-10', 'low', false, NULL, '2026-11-29 09:00+00', '2026-11-29 09:00+00'),
    (106, 1, 'Update team wiki: on-call page',
$note$
Pasted thread (I'm Alex). Subject: "On-call wiki page"

---
From: Ben Okafor
To: Alex
Date: Nov 24

Hey Alex,

I see "Update team wiki: on-call page" is still on your list. Honestly, I think we should just delete that task. Nobody reads the wiki. When people are on call they ask in the team chat or call me, and the chat history is more up to date than any page could be. Maintaining that page is busywork. I'd delete the task and the page with it.

Ben

---
From: Marta Silva
Date: Nov 25

I partly agree with Ben that the page is out of date: it still lists Sam's old phone number and the escalation path from before the reorg. But I don't agree that nobody reads it. The two people who joined this year both told me they read it the night before their first on-call week. It was the only place that explained what "sev 2" means.

---
From: Ben Okafor
Date: Nov 25

Fair point about new people. But then let's at least not spend time on it this month. Everyone is busy with the year-end freeze.

---
From: Alex
Date: Nov 26

Thanks both. I don't want to delete the task or the page. Marta's point decides it for me: Jonas starts on Jan 4 and he'll be on call in March, and I want the page to be right before then. But Ben is right that it's not urgent this week.

What needs updating:
- Phone numbers and the escalation path after the reorg.
- The severity definitions (sev 1 to sev 4), with an example for each.
- The handover checklist at the start and end of an on-call week.
- Links to the runbooks; three of them moved when we changed wikis.
- The rule about paging the secondary after 15 minutes without an answer.

---
From: Ben Okafor
Date: Nov 27

OK, you're the boss. If we keep it, could the handover checklist include checking the alert silences? People forget to remove them.

---
From: Alex
Date: Nov 27

Good one, added to the list.

---
From: Alex
Date: Dec 1

Final word on this, so I don't revisit it: we keep the task, we do not delete it. It's not urgent and the freeze is on, so push the due date to Dec 18 (2026-12-18). Priority stays low.

---
From: Marta Silva
Date: Dec 1

Sounds good. I can review the severity definitions when you have a draft.

---
Draft of the severity definitions:
- Sev 1: the product is down or data is at risk for many customers. Page the secondary immediately and post in the incident channel. Example: the deploy pipeline pushed a broken database migration.
- Sev 2: a major feature is broken for many customers, or the product is down for a few. Work on it now; tell the team lead. Example: logins fail for customers on one region.
- Sev 3: a feature is degraded, there is a workaround. Fix during office hours. Example: search results are slow.
- Sev 4: cosmetic or internal only. Create a ticket. Example: a dashboard shows the wrong label.

Current escalation path (to be confirmed after the reorg):
1. Primary on call.
2. Secondary on call after 15 minutes without an answer.
3. Team lead (Alex).
4. Head of engineering.

Runbooks that moved: database failover, certificate renewal, and the build system restart. New links are in the shared drive document "runbook links".
$note$,
     '2026-12-11', 'low', false, NULL, '2026-11-12 09:00+00', '2026-11-12 09:00+00'),
    (107, 1, 'Complete quarterly security training',
$note$
Pasted thread (I'm Alex). Subject: "Q4 security training - reminder and deadline"

---
From: IT Security (Hannah Brooks)
To: All team leads
Date: Nov 23

Dear team leads,

This is a reminder that every employee must complete the quarterly security awareness training. This quarter's module covers phishing, handling customer data, password managers, and reporting incidents. It takes about 50 minutes and can be done in two sittings.

As of today, 61 percent of employees have completed it. The deadline is Dec 8.

As a reminder, team leads must also complete the additional module for managers, which covers access reviews and offboarding (another 30 minutes).

Thanks,
Hannah

---
From: Alex
To: Hannah Brooks
Date: Nov 24

Hi Hannah,

Thanks for the reminder. My team is at 5 of 7 so far. I haven't done either module myself yet, I'll get to it next week.

Quick question: last quarter the deadline was moved twice. Is Dec 8 likely to move again? Several people are on holiday in mid-December and I'd like to plan around it.

Alex

---
From: IT Security (Hannah Brooks)
Date: Nov 25

Hi Alex,

No, this time the date is fixed. The external auditors are coming on Dec 9 and they will check the completion report on that day. Anyone who has not completed both modules (for managers) will be listed by name in the audit report, and their access to customer data will be suspended until they finish.

Please treat it as a priority.

Hannah

---
From: Alex
Date: Nov 25

Understood. I'll make sure my own modules are done well before the 8th and chase the two remaining people on my team.

---
From: Ben Okafor
Date: Nov 30

FYI I finished mine today. Sam is still missing; he says he'll do it Monday.

---
From: Alex
Date: Dec 1

Note to self after re-reading Hannah's mail: my access to customer data is needed for the Hamburg client escalation in the second week of December. I cannot afford to have it suspended. The date doesn't change, Dec 8 is right, but this has to be high priority, not medium. Set the priority of this task to high. Leave the due date as it is.

---
From: IT Security (Hannah Brooks)
To: All team leads
Date: Dec 2

Completion is now at 84 percent. Thank you to the teams already at 100 percent. Remaining team leads: please also check that you completed the manager module; it is a separate item in the training portal and is easy to miss.

---
Notes from the module overview, for when I actually take it:
- Phishing: check the sender's address, not just the display name. Report suspicious emails with the button in the mail client, don't forward them.
- Customer data: never copy customer data to personal devices or personal cloud storage. Use the anonymised staging data for debugging when possible.
- Password manager: the company password manager is mandatory for shared credentials. No passwords in chat or tickets.
- Incidents: report anything suspicious within one hour to security@, even if unsure.
- Manager module: quarterly access reviews (who has access to what), and offboarding (remove access on the last day, not later).

Team status (Dec 2):
- Alex: not started (both modules)
- Ben: done
- Marta: done
- Leo: done
- Priya: done (she's in legal but sits with us for the training report)
- Sam: not started, planned Monday
- Dana: done

The training portal link is in the IT newsletter from Nov 20.
$note$,
     '2026-12-08', 'medium', false, NULL, '2026-11-23 09:00+00', '2026-11-23 09:00+00'),
    (108, 1, 'Book Q1 planning-day venue (copy)',
$note$
Note to myself (Alex), written during the Q1 planning-day prep sync on Nov 28.

While Marta was going through the venue options, I added "Book Q1 planning-day venue" to my list, and then, because the app was slow and I clicked twice, a second identical task appeared. This is that second one. I renamed it "(copy)" so I'd notice it later.

The real task is the original one, task 102, "Book Q1 planning-day venue". It has the full meeting notes about the Linden Hotel, the budget and who books it. This copy has nothing that isn't in the original.

So: this task is a duplicate of task 102. Delete this one. Do not touch task 102 because of this note; it has its own instructions.

For the record, what I was writing when the duplicate appeared (it's all in the original too):

Venue options
- Harbour Loft: 25 people, nice light, old projector, expensive parking, catering only via their partner.
- Linden Hotel: two joinable rooms, 30 people, close to the station, decent catering, more expensive.
- Mill Street co-working: cheapest, shared kitchen, noisy at lunch.
- Our own meeting room: free, but people drift back to their desks.

Leo said the budget is 3,000 EUR including food. Linden quoted 2,600 with buffet lunch and coffee breaks.

Ben prefers the Linden because of the train station. Leo worries about cost but agreed when he saw the quote.

Planned date: Thursday Jan 14. Leo is away the week before.

Marta lives near the Linden and offered to go and pay the deposit on Saturday.

More on why the app duplicated the task: this has happened twice before, both times when I pressed Enter twice while the list was reloading. I mentioned it to the frontend team; they said the create button should be disabled while a request is in flight, and they'd fix it in the next release. Not my problem to fix, but worth knowing: if I see two identical tasks next to each other, the newer one is usually the accidental copy.

Other thoughts from the sync, unrelated to the venue:
- I want the planning day to end with a short list of decisions, not a long list of ideas. Last year we left with 40 sticky notes and no owner for any of them.
- I should ask Leo whether the planning-day budget can also cover a small gift for the external facilitator, if we get one. Probably 50 EUR at most.
- Jonas, the new hire, starts on Jan 4, ten days before the planning day. It's a good chance for him to meet everyone, but I should make sure he isn't overwhelmed. Maybe a short intro session with me on Jan 13.
- Remember to book a room for the follow-up meeting on Jan 15, where we turn the day's results into tickets.

What I want from the planning day, in my own words:
Three priorities for Q1 that everyone can repeat without looking at a slide. A list of things we stop doing, with at least three items on it. An on-call setup that people don't dread. And a clear owner for every decision.

What I'm afraid of:
That the day becomes a long status meeting. That the loudest people decide everything. That we agree on twelve priorities because nobody wants to say no.

How to avoid it:
An external facilitator (Marta is asking Noor). A pre-read so we don't spend the morning on numbers. Dot voting for the priorities. And me talking less than usual.

Reminder: delete this duplicate, keep 102.
$note$,
     '2026-12-12', 'medium', false, NULL, '2026-11-28 09:00+00', '2026-11-28 09:00+00'),
    (109, 1, 'Renew SSL certificates',
$note$
Pasted thread (I'm Alex). Subject: "SSL certificates - renewal"

---
From: Alex
To: Sam Novak
Date: Nov 25

Hi Sam,

The task to renew our SSL certificates is due on Dec 6. The certificates for the customer-facing domains expire on Dec 12. Can you check what we need to do this year? Last year it was a manual process with the old provider and took an afternoon.

Alex

---
From: Sam Novak
Date: Nov 26

Hi Alex,

Good news: since we moved to the new certificate provider in the spring, renewals are automatic. The provider renews 30 days before expiry and installs the certificates through the integration with our load balancer. I checked the dashboard and all six domains show "auto-renew: on".

So there's nothing to do. You can delete the task.

Sam

---
From: Alex
Date: Nov 26

Great, thanks Sam. In that case, delete the task, the provider handles it. One less thing on the list.

---
From: Sam Novak
Date: Dec 1

Alex, wait. Don't delete the SSL task yet.

I looked at the dashboard again this morning because something didn't add up: if the provider renews 30 days before expiry, the certificates expiring on Dec 12 should have been renewed around Nov 12. Four of the six domains were. Two were not: the API domain and the status page domain. The dashboard says "renewal failed: domain validation". Looks like the DNS records the provider uses to validate ownership were removed during the DNS cleanup in October.

So these two will expire on Dec 12 unless we fix the DNS records and trigger the renewal manually. The others are fine.

---
From: Alex
Date: Dec 1

Thanks for catching that. That's a different story. So we need to:
1. Restore the validation DNS records for the two domains.
2. Trigger a manual renewal in the provider dashboard.
3. Check the new certificates are installed on the load balancer.
4. Set up an alert for failed renewals, so we don't depend on someone looking at the dashboard.

How long does that take?

---
From: Sam Novak
Date: Dec 2

Steps 1-3 take an hour or so, but DNS changes need a change request, and the change board only meets on Tuesdays. The next one is Dec 8. So the earliest we can do it is Dec 8 after the board, and I'd like a day of margin before the Dec 12 expiry in case validation takes time. Step 4 I can do any time.

---
From: Alex
Date: Dec 2

Correction to what I said on Nov 26: do NOT delete this task. We keep it. The work happens right after the change board, so move the due date to Dec 9 (2026-12-09). Priority stays high.

Sam, please file the change request today so it's on the Dec 8 agenda.

---
From: Sam Novak
Date: Dec 2

Change request filed: CR-2291. I'll also write up what happened for the incident log, since it would have been an outage.

---
Notes:
- The two affected domains: the API domain and the status page domain. The four others renewed fine.
- Root cause: validation records deleted in the October DNS cleanup. The cleanup script treated them as unused because nothing in our code references them.
- Follow-up for later (not part of this task): add a comment to those DNS records, and exclude them from the cleanup script.
- The code-signing certificate comes from the same provider and uses the same validation method. Sam thinks it failed for the same reason; that one has its own task.
- Expiry of the two failing certificates: Dec 12, at midnight UTC.
$note$,
     '2026-12-06', 'high', false, NULL, '2026-11-18 09:00+00', '2026-11-18 09:00+00'),
    (110, 1, 'Replace office printer',
$note$
Pasted thread (I'm Alex). Subject: "Office printer replacement"

---
From: Facilities (Oskar Lund)
To: Alex
Date: Nov 20

Hi Alex,

Following your request, we've ordered a replacement for the printer on the third floor. The old one has had the paper-jam problem for months, and the repair company says the part is no longer made.

The new model is a larger multifunction printer (print, scan, copy). Delivery is planned for the last week of November. We will install it and take the old one away.

Oskar

---
From: Alex
Date: Nov 21

Thanks Oskar. Does the new printer need a different toner? We still have three cartridges for the old one in the cupboard, and I have a task to order more toner.

---
From: Facilities (Oskar Lund)
Date: Nov 24

The new printer comes with a starter set of toner (all four colours) that lasts about 6,000 pages, which is several months for your floor. After that, toner is ordered centrally by facilities through the supplier contract, not by the teams. So you don't need to order any toner yourselves anymore.

The old cartridges don't fit the new model. We'll collect them for recycling when we install the new one.

---
From: Facilities (Oskar Lund)
Date: Dec 1

Hi Alex,

The new printer was installed this morning and is working. It's set up on the network as "floor3-mfp". The old printer and the three old cartridges were taken away for recycling. Scanning to email works; scanning to the shared drive needs one more setting from IT, which they'll do this week.

Let me know if anything doesn't work.

Oskar

---
From: Alex
Date: Dec 1

Thanks Oskar, it works great. I printed a test page and scanned a document to email without problems.

---
My notes, Dec 2:
The printer is replaced, so this task is finished: mark it as done.

And because the new printer came with its own toner, and toner is ordered centrally from now on, my other task "Order printer toner" (task 126) is also finished, there's nothing left to order. Mark task 126 as done as well.

Other things I noticed:
- The new printer prints double-sided by default. Some people complained it uses more paper when they need single pages for signatures; there's a setting in the print dialog.
- The scan-to-drive setting is still missing. IT has a ticket for it. Not my task.
- Floor 2 asked whether they could use our printer while theirs is being repaired. Fine with me, Oskar has added them.

Installation details from Oskar's checklist (for reference):
- Network name: floor3-mfp
- Location: same spot as the old printer, next to the kitchen
- Default: double-sided, black and white
- Colour printing: enabled, counted per user
- Secure print: enabled, documents are released with the badge
- Scan to email: working
- Scan to shared drive: pending IT ticket
- Starter toner: installed, approx. 6,000 pages
- Next toner: ordered centrally by facilities when the printer reports below 10 percent

Old printer: collected Dec 1, sent for recycling with the three spare cartridges.
$note$,
     '2026-12-07', 'medium', false, NULL, '2026-11-14 09:00+00', '2026-11-14 09:00+00'),
    (111, 1, 'Collect team feedback on the reorg',
$note$
Pasted thread (I'm Alex). Subject: "Reorg feedback - timing"

---
From: Dana Whitfield (HR)
To: All team leads
Date: Nov 22

Dear team leads,

Now that the reorg has been in place for six weeks, we want to understand how it's going for people. HR will run an anonymous survey for all teams. Results will be shared per team with the team lead, as long as a team has at least five responses, so nobody can be identified.

Please do not run your own feedback rounds on the reorg before the survey. We've seen in the past that people get tired of answering the same questions twice, and the response rate drops.

The survey will go out in December. I'll let you know the exact date.

Dana

---
From: Alex
To: Dana
Date: Nov 23

Hi Dana,

Thanks. I have a task on my list to collect feedback from my team on the reorg, due Dec 15. Should I just wait for your survey, then?

And is there a way to add one or two team-specific questions? My team moved under a new director, and I'd like to know how the new weekly reporting is working for them.

Alex

---
From: Dana Whitfield (HR)
Date: Nov 25

Hi Alex,

Yes, please wait for the survey. Team-specific questions: we can add up to two per team. Send them to me by Dec 4.

Once the survey has gone out and results are in, feel free to have your own follow-up conversations with your team. That's actually what we recommend: use the results as a starting point.

I don't know yet whether the survey goes out before or after Dec 15. It depends on the works council's approval. I'll confirm as soon as I know.

Dana

---
From: Alex
Date: Nov 26

OK. Note to self: do not touch this task until Dana sends the survey. Don't change its date or anything else before then; I'll decide what to do with it once I know the survey date.

My two questions for the survey, to send to Dana by Dec 4:
1. "How useful do you find the new weekly reporting to the director?" (scale 1-5, plus comment)
2. "What is one thing that got harder for you since the reorg?" (free text)

---
From: Ben Okafor
Date: Nov 28

Alex, people are already talking about the reorg at lunch. Shouldn't we do a quick round now instead of waiting? We could move your task to this week.

---
From: Alex
Date: Nov 28

I understand, Ben, but HR asked us explicitly to wait, and I agree with the reason. We wait for Dana. No changes to the feedback task until then. If people want to talk, my door is open, that's different from a feedback round.

---
From: Dana Whitfield (HR)
Date: Dec 2

Quick update: the works council meets on Dec 7. I'll know the survey date after that. Still collecting team questions until Dec 4.

---
Notes:
- Sent my two questions to Dana on Dec 2 (done, separate from this task).
- Waiting for the survey date. The task stays exactly as it is until then.
- Ideas for the follow-up conversation once results are in: one-on-ones rather than a group session, because the group session after the last reorg turned into a complaint round.
$note$,
     '2026-12-15', 'medium', false, NULL, '2026-11-22 09:00+00', '2026-11-22 09:00+00'),
    (112, 1, 'Plan team holiday lunch',
$note$
Notes to myself (Alex) about the team holiday lunch.

Last year the company paid for a holiday lunch per team. This year the budget for team events was cut, and Leo confirmed in October that there is no money for a holiday lunch. A few people were disappointed, so I offered to organise one privately: everyone pays for themselves, it's outside working hours (Saturday Dec 19), and it's optional. Partners and kids welcome.

Since it's not a company event and I'm doing it in my free time, it doesn't belong on my Work list. Move this task to my Home list, where I keep my private to-dos. Keep the date and priority as they are.

What I've done so far
- Asked the team in the chat who'd come. Eleven people so far including partners and two kids.
- Shortlisted three restaurants:
  - Trattoria Bellini: good for groups, has a kids' menu, 25-35 EUR per person. Needs a booking at least two weeks ahead for groups over ten.
  - The Greenhouse Café: mostly vegetarian, nice atmosphere, a bit small for twelve plus.
  - Brauhaus am Markt: big tables, loud, cheap. Leo loves it, Marta hates it.
- Marta and Priya are vegetarian, Sam doesn't eat pork, Dana's son has a nut allergy.

Leaning towards Trattoria Bellini. Need to book by about Dec 5 for the 19th.

Chat poll results (Nov 30)
Trattoria Bellini: 6 votes
Greenhouse Café: 3 votes
Brauhaus: 2 votes

Messages from the chat, copied so I don't lose them:

Leo: "Happy to come, can't do the 12th but the 19th works. Brauhaus would be my pick but whatever the majority wants."
Marta: "Bellini please, they have proper vegetarian options. Bringing my partner."
Sam: "I'll come for the lunch but have to leave by 3."
Priya: "In! Is it OK if I bring my sister? She's visiting that week."
Ben: "Count me and my wife in. No preference."
Dana: "Coming with my son (he's 9, nut allergy, I'll talk to the restaurant myself)."

Things to remember
- Ask the restaurant for one long table rather than two small ones.
- Ask about the nut allergy (Dana will call herself, but I should mention it in the booking too).
- Nobody should feel obliged to come; I made that clear in the chat.
- It's not a work event, so no expenses, no invitations through the work calendar, no budget code.
- Priya's sister is fine, of course.

Rough budget per person: 30 EUR plus drinks. People pay at the end; the restaurant can split by table, or we use the payment app.

Gift idea: a small secret-santa with a 10 EUR limit? Marta likes the idea, Ben thinks it's a hassle. Optional, people can opt in.

Timeline (personal)
- Dec 5: book Trattoria Bellini for Dec 19, 12:30, about 12 people.
- Dec 12: confirm the final number with the restaurant.
- Dec 16: remind everyone in the chat.
- Dec 19: lunch.

The task's due date (Dec 16) is the reminder day. That's fine. Just move it to Home.
$note$,
     '2026-12-16', 'low', false, NULL, '2026-11-21 09:00+00', '2026-11-21 09:00+00'),
    (113, 1, 'Review contractor invoices',
$note$
Pasted thread (I'm Alex). Subject: "Contractor invoices - November"

---
From: Accounts Payable (Rui Costa)
To: Alex
Date: Nov 27

Hi Alex,

We received the November invoices from your two contractors:
- Kessler Consulting: 38 days at the agreed day rate, total 22,800 EUR.
- Northwind Data: fixed monthly fee for the data migration support, 9,500 EUR.

As usual, we need your approval that the work was delivered before we pay. Please check the hours and confirm in the finance portal.

Our normal deadline for approvals is the 5th of the month.

Rui

---
From: Alex
Date: Nov 28

Hi Rui,

Thanks. 38 days from Kessler seems high for November; there were only 20 working days. I'll check whether that includes both of their consultants. Northwind looks right.

I have it on my list for Dec 5.

Alex

---
From: Kessler Consulting (Elena Kessler)
To: Alex
Date: Nov 29

Hi Alex,

Rui forwarded your question. Yes, the 38 days are for two consultants: Jakob worked 20 days and I worked 18. The timesheets per person are attached. You'll see I was out on Nov 6 and 7.

Elena

---
From: Alex
Date: Nov 30

Thanks Elena. The timesheets match what I saw on the project board. All good.

---
From: Accounts Payable (Rui Costa)
Date: Dec 1

Hi Alex,

Small change this month: because of the year-end closing, the payment run moves to Dec 7, and we need all approvals one day earlier than usual, so by the 4th, not the 5th. Sorry for the short notice; the whole company got the same message.

If an approval is missing on the 4th, the invoice is paid in January.

Rui

---
From: Alex
Date: Dec 1

No problem, Rui. I'll approve both by the 4th. Elena would not be happy with a January payment.

Note to self: the deadline is now one day earlier. Move this task's due date to Dec 4 (2026-12-04). Keep it high priority.

---
From: Northwind Data (Paul Hagen)
To: Alex
Date: Dec 2

Hi Alex,

Just checking the November invoice arrived; our accounting system shows it as sent on Nov 26. Also, a heads-up that from January the monthly fee goes up by 3 percent, as per the contract's yearly adjustment.

Paul

---
From: Alex
Date: Dec 2

Hi Paul, yes, it arrived and will be paid in the December run. Noted on the January increase.

---
Notes for the approval:
- Kessler: 38 days (Jakob 20, Elena 18), matches timesheets and the project board. Approve 22,800 EUR.
- Northwind: fixed fee, 9,500 EUR. Approve.
- Both via the finance portal, "Approvals" tab, by Dec 4.

Reminders for next month:
- The December invoices will cover the holiday period. Kessler said Jakob is off from Dec 21, Elena from Dec 23.
- Check the Northwind January invoice includes the 3 percent increase and nothing else.
- Kessler's contract ends Mar 31. Decide by end of January whether to extend.

Budget check (contractors, Q4):
October: 21,600 + 9,500 = 31,100
November: 22,800 + 9,500 = 32,300
December (estimate): 15,000 + 9,500 = 24,500
Q4 total (estimate): 87,900. Budget: 90,000. We're within budget, just.
$note$,
     '2026-12-05', 'high', false, NULL, '2026-11-27 09:00+00', '2026-11-27 09:00+00'),
    (114, 1, 'Order team laptops',
$note$
Pasted thread (I'm Alex). Subject: "Team laptops - order"

---
From: Procurement (Ines Fischer)
To: Alex
Date: Nov 24

Hi Alex,

Your order for four laptops (three replacements and one for the new hire, Jonas) is approved. The supplier has them in stock.

They can deliver to the office in 10-12 working days, or you can pick them up at their warehouse at the industrial park, which is faster: they'd be ready in three days.

Ines

---
From: Ines Fischer (Procurement)
Date: Nov 25

Actually, my suggestion: pick them up. Move your task to your Errands list and just drive over one afternoon. It's quicker and you'd have them well before Christmas.

---
From: Ben Okafor
Date: Nov 25

+1 to picking them up, I can come along if you need help carrying.

---
From: Alex
Date: Nov 26

Thanks Ines, thanks Ben. I thought about it, but no: I don't want to pick them up. Four laptops in my private car, on my own insurance, isn't a good idea, and the IT team needs to register the serial numbers at goods receipt anyway, which only works when they're delivered to the office. So the task stays in Work, not Errands. Please arrange delivery to the office.

Delivery in 10-12 working days means around Dec 10-14, which is fine: only Jonas really needs his by Jan 4, and the three replacements aren't urgent; the old laptops still work.

That also means the task isn't urgent anymore. Lower its priority to low. Keep the due date as it is (Dec 20); that's my deadline to check they've arrived and been set up.

---
From: Procurement (Ines Fischer)
Date: Nov 27

Understood, delivery to the office it is. Delivery reference: PO-88214. Expected between Dec 10 and Dec 14.

---
From: IT Service Desk (Kai Brandt)
Date: Dec 1

Hi Alex,

We've been told about the delivery. Once they arrive we'll register them and install the standard image, which takes a day. We'll need to know who gets which laptop. Also: the old laptops need to be wiped and returned to us within two weeks of the new ones being handed out.

Kai

---
From: Alex
Date: Dec 1

Thanks Kai. Allocation:
- Laptop 1: Jonas Meyer (new hire), needed by Jan 4.
- Laptop 2: Sam Novak (his battery is dying).
- Laptop 3: Marta Silva (four years old).
- Laptop 4: Leo Hartmann (four years old).

I'll ask the three to back up their data before the swap.

---
Notes:
- Order: 4 laptops, standard developer configuration, 32 GB, approved Nov 24.
- Delivery to office, PO-88214, Dec 10-14.
- IT registration and imaging: one day after delivery.
- Allocation: Jonas, Sam, Marta, Leo.
- Old laptops: wipe and return to IT within two weeks of handover.
- Task stays in Work, priority low, due Dec 20.

Background, for the planning day: we've replaced laptops ad hoc for years. I'd like to propose a fixed four-year cycle so we can plan the budget. Leo agrees in principle; it'd be about 1,500 EUR per person per four years. Something for the Q1 budget discussion, not this task.

Thoughts on the developer configuration: 32 GB has been enough for everyone except Sam, who runs the full local stack with the data pipeline. He asked for 64 GB, but procurement's standard configuration doesn't offer it this cycle. I told him we'd revisit it if he hits the limit. Not part of this order.
$note$,
     '2026-12-20', 'medium', false, NULL, '2026-11-17 09:00+00', '2026-11-17 09:00+00'),
    (115, 1, 'Write Q4 retrospective',
$note$
Notes to myself (Alex): Q4 retrospective, draft outline. Due Dec 19, before people go on holiday.

The retro is a written document I share with the team and the director, followed by a one-hour discussion in the first week of January. Last year's was too long (14 pages) and nobody read it fully. This year: four pages at most.

Outline (draft 2)

1. What we set out to do in Q4
- Migrate the deploy pipeline to the new build system.
- Cut alert noise by half.
- Onboard the two product teams onto the shared services.
- Hire one engineer.

2. What happened
- Pipeline migration: slipped twice. 60 percent of services migrated. The remaining 40 percent depend on the old artifact store, which we didn't plan for.
- Alert noise: not started. We spent the time on incidents instead.
- Shared services: done for one team, the second starts in January.
- Hiring: done. Jonas starts on Jan 4.

3. What went well
- Incident response got faster. Median time to acknowledge went from 11 minutes to 4.
- The new on-call handover checklist (once updated) is being used.
- Collaboration with the product teams improved after we started the fortnightly office hours.

4. What didn't go well
- We committed to too much. Four goals plus a reorg was too much.
- The migration estimate ignored the artifact store dependency. We discovered it in week 3.
- Three sev-2 incidents in October, two caused by our own changes.

5. What we change in Q1
- Fewer goals: three at most, decided at the planning day.
- Every goal gets a pre-mortem: what could make it slip?
- Change freeze around the release weeks of the product teams.

Feedback from Marta on draft 1, Nov 30:
"Good, much shorter than last year. Two things: the incident numbers need context (Q3 had more incidents but smaller ones), and section 5 should say who owns each change. Otherwise it reads well."

Feedback from Leo, Dec 1:
"I'd add a line on cost: we were 3 percent under budget, mostly because hiring took longer. Not a big deal but the director will ask."

My reply to both, Dec 1:
"Thanks, I'll add both. The outline is fine as it is; I'll write the full text in the week of Dec 14. Nothing changes about the task: same due date, same priority."

Numbers for section 2 and 3, collected so far:
- Services migrated: 31 of 52.
- Alert rules: 412 (unchanged).
- Alerts fired in Q4: 1,840, of which 410 out of hours.
- Median time to acknowledge: 4 minutes (Q3: 11).
- Incidents: Q4 9 (3 sev-2, 6 sev-3); Q3 14 (1 sev-2, 13 sev-3).
- Budget: 3 percent under.

Things I should not forget:
- Thank Sam for the certificate catch (the SSL renewal near-miss in early December).
- Mention the reorg once, factually, without opinions. The HR survey will cover the feelings.
- Don't make it a status report. The question is "what did we learn", not "what did we do".

Writing plan:
- Dec 14-16: full draft.
- Dec 17: Marta and Leo review.
- Dec 18: final edits.
- Dec 19: share.
$note$,
     '2026-12-19', 'medium', false, NULL, '2026-11-24 09:00+00', '2026-11-24 09:00+00'),
    (116, 1, 'Cancel old analytics subscription',
$note$
Pasted thread (I'm Alex). Subject: "Subscription cancellation - InsightMetrics"

---
From: Alex
To: InsightMetrics Support
Date: Nov 24

Hello,

We'd like to cancel our company subscription to InsightMetrics (account: platform-team, plan: Team Annual). We moved our dashboards to the in-house analytics tool in October and no longer use your product.

Our annual term renews on Dec 15. Please confirm the cancellation takes effect at the end of the current term and that we won't be charged for the next year.

Regards,
Alex

---
From: InsightMetrics Support (Carla)
Date: Nov 25

Hi Alex,

Sorry to see you go! Before we process the cancellation, would you be interested in a 40 percent discount on the next annual term? We've also released a new integration with your in-house analytics tool that might be useful.

Carla

---
From: Alex
Date: Nov 25

Hi Carla, thanks for the offer, but no. Please go ahead with the cancellation.

---
From: InsightMetrics Support (Carla)
Date: Nov 30

Hi Alex,

Your cancellation is confirmed.

Account: platform-team
Plan: Team Annual
Cancellation reference: IM-CX-55120
Effective: end of the current term (Dec 15)
Next charge: none

You can export your dashboards and data until Dec 15. After that, the account is deleted within 30 days.

Thank you for having been a customer.

Carla

---
From: Alex
To: Finance (Sofia Lindqvist)
Date: Nov 30

Hi Sofia,

FYI: I cancelled the InsightMetrics subscription (reference IM-CX-55120), effective Dec 15. There should be no further charges. Please remove it from the list of recurring payments for our cost center.

Alex

---
From: Finance (Sofia Lindqvist)
Date: Dec 1

Thanks Alex, removed from the recurring payments list.

---
My notes, Dec 1:
The subscription is cancelled and confirmed, finance knows, nothing else to do. Mark this task as done.

Data export: we exported everything we needed in October, during the migration. Ben double-checked on Nov 28 that the old dashboards are all recreated in the in-house tool. So no export needed before Dec 15.

Money saved: 4,800 EUR a year. Worth mentioning in the Q4 retro under cost.

For the record, what we used InsightMetrics for:
- Deploy frequency dashboard
- Incident timeline dashboard
- Alert volume per service
- Weekly report to the director (exported as PDF)

All four now exist in the in-house tool. The weekly report is generated automatically on Monday mornings.

Lesson for next time: we paid for two months of InsightMetrics after the migration because nobody owned the cancellation. Add "cancel the old tool" as a step in any migration plan.

Other subscriptions to review in January (not this task):
- The diagramming tool: 14 seats, 6 active users.
- The status page provider: needed, but we might move to a cheaper plan.
- The old log search tool: still used by two product teams, check with them.
$note$,
     '2026-12-08', 'low', false, NULL, '2026-11-16 09:00+00', '2026-11-16 09:00+00'),
    (117, 1, 'Prepare Q1 budget draft',
$note$
Pasted thread (I'm Alex). Subject: "Q1 budget draft"

---
From: Leo Hartmann
To: Alex
Date: Nov 20

Hi Alex,

Finance wants the Q1 budget drafts from all teams by mid-December. I see you have the task on your list for Dec 12. Do you want me to help? I did the Q4 one with you, so I know where the numbers come from.

Leo

---
From: Alex
Date: Nov 21

Thanks Leo, that would help. Let's do it together like last time. Given the deadline, make this task high priority. I'll set it up.

---
Note to self, Nov 21: raise the priority to high. (I didn't get round to it.)

---
From: Head of Engineering (Mira Chen)
To: Alex, Leo
Date: Nov 27

Hi both,

As part of the reorg, budget ownership for the platform area moves to Leo from Q1 on. Alex, you'll keep approval rights for your team's spending, but the planning and drafting of the budget is Leo's responsibility from now on. Leo will work with finance directly.

This also means the Q1 draft is Leo's. Alex, please give him whatever input he needs.

Mira

---
From: Leo Hartmann
Date: Nov 27

Understood. Alex, I've created my own task for the Q1 budget draft on my list. I'll ask you for input on headcount, contractors and tools; everything else I can get from finance.

---
From: Alex
Date: Nov 28

Makes sense, thanks Mira and Leo.

Note to self, superseding what I wrote on Nov 21: forget the priority change. This task is no longer mine at all: Leo owns the budget draft and has his own task for it. Delete this task from my list. My input to Leo is a separate, small thing; I'll just answer his questions when he asks.

---
From: Leo Hartmann
Date: Dec 1

Alex, first questions for the draft:
1. Headcount: Jonas from Jan 4, and the open position: do you expect to fill it in Q1?
2. Contractors: Kessler until Mar 31, Northwind for the whole quarter?
3. Tools: anything new? Anything to cancel (I saw InsightMetrics is gone)?

---
From: Alex
Date: Dec 1

1. The open position: realistically March at the earliest, so budget one month.
2. Yes to both. Kessler might be extended, decision end of January.
3. Nothing new. Possibly a cheaper status page plan, I'll check in January.

---
Notes, for my own reference:
- Q4 budget for comparison: personnel 410k, contractors 90k, tools 38k, training 12k, travel 9k.
- Training budget: I'd like to keep 12k; Leo knows.
- Travel: the Hamburg client might pay part of the travel costs in Q1; not certain.
- The planning day (Jan 14) is paid from the Q4 events budget, not Q1.

So: delete this task. Leo has it.
$note$,
     '2026-12-12', 'medium', false, NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (118, 1, 'Archive old project folders',
$note$
Pasted thread (I'm Alex). Subject: "Old project folders on the shared drive"

---
From: Alex
To: Sam Novak
Date: Nov 18

Hi Sam,

You offered to help archive the old project folders on the shared drive. The drive is at 91 percent and IT keeps sending warnings. Projects finished before 2024 can be zipped and moved to the archive storage, which is cheaper and read-only.

There are about 40 project folders. Can you start with the biggest ones?

Alex

---
From: Sam Novak
Date: Nov 25

Hi Alex,

I archived the biggest folders: the old billing project, the mobile app v1, and the data warehouse pilot. That freed 1.8 TB. The drive is at 74 percent now and the warnings have stopped.

I think that's good enough. You can mark the archiving task as done.

Sam

---
From: Alex
Date: Nov 26

Thanks a lot, Sam, that's a huge help.

But I don't think we're done. The warnings stopped, but the goal was to archive everything finished before 2024, not just to get under the warning level. Let me check what's left.

---
From: Alex
Date: Nov 29

I went through the drive. Of the 40 folders, 3 are archived (the big ones, thanks Sam). Of the remaining 37:
- 18 are pre-2024 projects that should be archived.
- 12 are still in use or from 2024-2025, they stay.
- 7 I'm not sure about; they belong to people who left. I've asked their old managers.

So roughly half of the work is still open. It's not done.

---
From: Sam Novak
Date: Nov 30

Fair enough. I can do the 18 in the week of Dec 14, after the year-end freeze. Zipping is slow, but it runs in the background.

---
From: Alex
Date: Dec 1

Final decision: the task is NOT done. Don't mark it done. It has no date at the moment, which is why it keeps getting ignored. Give it a due date of Dec 22 (2026-12-22), after Sam's week. Priority stays low; the warnings have stopped, so it's not urgent.

---
From: IT Service Desk (Kai Brandt)
Date: Dec 2

Thanks for the cleanup, the drive is at 74 percent. For the archive storage, remember that archived folders become read-only. If anyone needs to change an archived file, they have to request a restore, which takes a day.

---
Notes:
- Archived so far: billing (old), mobile app v1, data warehouse pilot. 1.8 TB freed.
- To archive (18): the 2019-2023 projects, list in the shared document "drive cleanup".
- Unsure (7): waiting for answers from former managers.
- Stay (12): current projects.
- Archive storage is read-only; restore takes one day.
- Sam does the zipping in the week of Dec 14.
- Due Dec 22, priority low.
$note$,
     NULL, 'low', false, NULL, '2026-11-18 09:00+00', '2026-11-18 09:00+00'),
    (119, 1, 'Renew software licences',
$note$
Pasted thread (I'm Alex). Subject: "Software licences - renewal timing"

---
From: Procurement (Ines Fischer)
To: Alex
Date: Nov 23

Hi Alex,

The annual licences for your team's software are up for renewal:
- The code editor licences (12 seats)
- The database client (6 seats)
- The API testing tool (8 seats)
- The diagramming tool (14 seats)

Total for the year: about 11,400 EUR.

In 2024 we bundled these licences into the Acme Facilities framework contract, because Acme's parent company resells them and gave us a better price that way. So the licence renewal is legally part of the same renewal as the Acme facilities contract, and the two have to be signed on the same date.

Ines

---
From: Alex
Date: Nov 24

Thanks Ines. I didn't remember they were bundled. That means this task follows whatever happens with the Acme contract. I have a separate task for the Acme facilities contract renewal, with the whole thread with legal and finance in its notes.

Before we renew: the diagramming tool has 14 seats but only 6 active users. Can we reduce it?

---
From: Procurement (Ines Fischer)
Date: Nov 25

Yes, seats can be reduced at renewal. Send me the new numbers. Everything else (timing, signing) follows the Acme contract, as I said.

---
From: Alex
Date: Nov 26

New numbers:
- Code editor: 12 seats (keep; Jonas joins in January, Sam's seat is reassigned).
- Database client: 6 seats (keep).
- API testing tool: 8 seats (keep).
- Diagramming tool: reduce from 14 to 8 seats.

That saves about 1,100 EUR.

---
From: Procurement (Ines Fischer)
Date: Nov 27

Got it. I'll prepare the renewal with the new seat counts. Let me know the signing date once the Acme contract date is settled.

---
From: Alex
Date: Dec 2

Note to self: the licence renewal gets signed together with the Acme facilities contract, on the same day. So this task's due date must be the same as the new due date we agreed for the Acme facilities contract renewal. That date is in the notes of that task (the decision from Dec 2 at the end of the thread with Priya and Tom). Set this task's due date to that same date. Nothing else changes: same list, same priority.

---
Seat usage, checked in the admin consoles on Nov 26:

Code editor (12 seats): Alex, Ben, Marta, Leo, Sam, Priya (uses it for contract templates), Dana (rarely), 4 contractors (Kessler: Jakob, Elena; Northwind: 2 people), 1 unassigned, will go to Jonas.

Database client (6 seats): Ben, Marta, Sam, Leo, Jakob, 1 spare for on-call.

API testing tool (8 seats): Ben, Marta, Sam, Leo, Alex, Jakob, Elena, 1 Northwind.

Diagramming tool (14 seats, 6 active in the last 90 days): Alex, Marta, Leo, Ben, Priya, Dana. The other 8 haven't logged in since summer. Reduce to 8 seats to leave two spare.

Costs (yearly, before reduction):
- Code editor: 12 x 290 = 3,480
- Database client: 6 x 199 = 1,194
- API testing tool: 8 x 240 = 1,920
- Diagramming tool: 14 x 186 = 2,604
- Bundle fee: 2,200
Total: 11,398 EUR

After reducing the diagramming tool to 8 seats: 11,398 - 6 x 186 = 10,282 EUR.

Reminder: Ines needs the signing date to prepare the paperwork. Send it to her as soon as I've updated this task.
$note$,
     '2026-12-05', 'medium', false, NULL, '2026-11-23 09:00+00', '2026-11-23 09:00+00'),
    (120, 1, 'Fix broken link on careers page',
$note$
Notes to myself (Alex) and a short thread with the web team.

---
From: Marketing (Joanna Price)
To: Alex
Date: Nov 26

Hi Alex,

A candidate wrote to us that the link to the "Platform Engineer" job ad on our careers page goes to a "page not found". Could your team have a look? I know the careers site isn't really yours, but the web team says the links are generated by the job board integration, which your team maintains.

Joanna

---
From: Alex
Date: Nov 26

Hi Joanna, thanks for the heads-up. Yes, the job board integration is ours. I'll look into it.

---
From: Ben Okafor
Date: Nov 28

Alex, I checked the careers page. It's not just one link. Three links are broken:
1. "Platform Engineer": points to the old job ID, which was closed and reopened under a new ID in November.
2. "Data Engineer": same problem, reopened in October.
3. "Engineering Manager": the job was filled in September, the ad was removed, but the link is still on the page.

All three have the same cause: our integration caches the job IDs and never refreshes them when a job is closed or reopened. The fix is to refresh the cache every night, and to drop jobs that no longer exist.

Ben

---
From: Alex
Date: Nov 29

Thanks Ben, that explains it. Then the task title is wrong: it's not one broken link, it's three, and the fix is in the integration, not the page.

Rename this task to exactly: Fix careers page links

Keep everything else as it is (due date Dec 4, priority medium, Work list). The title is the only thing that changes.

---
From: Ben Okafor
Date: Nov 30

I can do the fix on Monday. It's small: a nightly job that refreshes the job IDs, plus a check that removes links to jobs that don't exist anymore. I'll add a test that would have caught it.

---
From: Marketing (Joanna Price)
Date: Dec 1

Thank you both. Could you let me know when it's fixed? I'd like to tell the candidate. Also, we're posting two new jobs next week, so it'd be great if it's fixed before then.

---
From: Alex
Date: Dec 1

Joanna, Ben is fixing it on Monday; I'll let you know once it's live. New jobs posted after the fix will work automatically.

---
Technical notes from Ben:
- The integration lives in the "jobs-sync" service.
- Current behaviour: job IDs are fetched once when a job is first published and stored in the database. Never refreshed.
- New behaviour: a nightly job fetches all open jobs from the job board API, updates the stored IDs, and marks jobs that no longer exist as closed. Closed jobs are hidden on the careers page.
- Test: a job is closed and reopened under a new ID; after the nightly job, the careers page links to the new ID.
- Edge case: the job board API sometimes returns an empty list during maintenance. In that case, don't close everything; skip the update and log a warning.

Candidate who reported it: their email is in Joanna's message in the marketing inbox, not here. Joanna will reply to them herself.

Reminder: the title of this task should be "Fix careers page links", spelled exactly like that.
$note$,
     '2026-12-04', 'medium', false, NULL, '2026-11-26 09:00+00', '2026-11-26 09:00+00'),
    (121, 1, 'Book flights for Berlin conference',
$note$
Notes to myself (Alex) about the Berlin conference trip, plus a short thread.

The conference: PlatformCon Berlin, Jan 20-22. I'm giving a talk on the 21st. The company pays travel and hotel; the conference ticket is free for speakers.

---
From: Travel desk (Nina Albrecht)
To: Alex
Date: Nov 25

Hi Alex,

We can book your flights to Berlin through the travel agency as usual. Please send us your preferred times. Note that from Dec 1 the agency is changing its booking system, and we expect delays of up to a week for new bookings in the first half of December.

Alternatively, you can book yourself and claim the cost through expenses, as long as it's economy class and within the policy limit of 450 EUR return.

Nina

---
From: Alex
Date: Nov 26

Thanks Nina. With the agency delays, I think I'll book myself.

---
From: Alex
Date: Nov 29

Checked prices: a direct flight on Jan 20 morning, back on Jan 22 evening: 312 EUR return. Prices go up after the first week of December, the airline's site says. So I want to book soon.

I don't have time during the work week, so I'll do it on Sunday Dec 6, at home, with my own card, and claim it through expenses.

Since I'm booking it myself at the weekend, from home, this is an errand now, not desk work. Move this task to my Errands list, and set its due date to Dec 6 (2026-12-06). Priority stays high.

---
From: Travel desk (Nina Albrecht)
Date: Nov 30

That's fine. For the expense claim, please attach the booking confirmation and the invoice. The hotel we can still book for you through the agency, since the conference hotel has a company rate. Do you want that?

---
From: Alex
Date: Nov 30

Yes please, book the hotel through the agency: the conference hotel, Jan 20-22, two nights.

---
From: Travel desk (Nina Albrecht)
Date: Dec 1

Hotel booked: Hotel Spreeblick, Jan 20-22, two nights, confirmation HS-77120. Paid centrally.

---
Talk preparation (separate from this task):
- Title: "Fewer alerts, better sleep: what we learned cutting alert noise".
- 30 minutes plus 10 minutes of questions.
- Slides due to the organisers by Jan 10.
- Marta reviews the slides; dry run with the team on Jan 15.

Packing reminders:
- Laptop adapter for the conference projector (they use HDMI).
- Business cards (ask Dana, she has the new ones).
- Speaker badge is picked up on site.

Flight options I looked at:
1. Direct, Jan 20 07:10, back Jan 22 19:45: 312 EUR. Best.
2. Via Frankfurt, Jan 20 06:00, back Jan 22 18:30: 268 EUR, but a 2-hour layover.
3. Train: 6 hours each way, 189 EUR. Too long for me with the talk the next day.

Going with option 1 on Dec 6.
$note$,
     '2026-12-09', 'high', false, NULL, '2026-11-25 09:00+00', '2026-11-25 09:00+00'),
    (122, 1, 'Client pitch slides',
$note$
Note to myself (Alex), Nov 27.

I created this task ("Client pitch slides") in a hurry during the sales call yesterday, before I remembered that I'd already created "Prepare slides for client pitch" (task 125) the week before. Task 125 is the real one: it has the full brief from the sales team, the client background, the structure Marta and I agreed on, and the list of who does what.

This one is a duplicate of task 125 and adds nothing. Delete this task (122). Keep task 125 as it is; don't change it because of this note.

What I typed into this task during the call, before I noticed the duplicate (all of it is in 125 already):

Client: Hollis & Grant, logistics company, 3,000 employees.
Pitch date: Dec 14, at their office.
They want: a platform for their internal developer teams, similar to what we built for ourselves.
Our team's part: 20 minutes on how we run the platform, plus questions.
Sales lead: Victor Ramos.

Victor's notes from the call, as he said them:
"They're comparing us with two other vendors. Their CTO cares about reliability numbers, not features. Their developers complain about slow deploys. Bring real numbers: deploy frequency, incident numbers, time to recover. Keep it short; their last vendor pitch was 90 slides and they hated it."

My first thoughts on the slides:
1. Who we are: the platform team, seven people.
2. What we run: deploy pipeline, shared services, monitoring.
3. Numbers: deploys per day, median deploy time, incidents per quarter, median time to acknowledge.
4. One story: the October incident and what we changed.
5. What it would look like for them.

Marta's comment, in the call chat: "Don't show the October incident in a pitch, show the SSL near-miss instead: it went well and shows how we catch things." Interesting point; it's in task 125's notes and we'll decide there.

More background on the client, from Victor's CRM entry:
- Hollis & Grant runs 14 warehouses across four countries.
- Their internal IT has about 120 developers in 11 teams.
- They use three different deploy tools today, one per region, which is part of their pain.
- Their CTO, Dr. Amara Osei, joined in June from a cloud provider. She is technical and will ask detailed questions.
- They had a major outage in their warehouse management system in September, which is why reliability matters so much to them right now.

Practical details:
- Their office is a 40-minute drive. Victor is driving; Marta and I go with him.
- They have a projector with HDMI. Bring an adapter anyway.
- The meeting is 90 minutes in total: 15 minutes intro by Victor, 20 minutes ours, 20 minutes the product demo by the sales engineer, the rest questions.

Again: the real task is 125. Delete this duplicate.
$note$,
     '2026-12-11', 'high', false, NULL, '2026-11-26 09:00+00', '2026-11-26 09:00+00'),
    (123, 1, 'Schedule 1:1s with the new team',
$note$
Notes to myself (Alex): 1:1s with the new team structure.

After the reorg, two people moved into my team (Leo from the data team, Priya sits with us for the contracts work) and one moved out (Tomas, now in the product area). I want to set up regular 1:1s with everyone in the new setup: every two weeks, 30 minutes, same time each slot.

Current list of people: Ben, Marta, Leo, Sam, Jonas (from Jan 4). Priya is not my report, so no 1:1, just a monthly coffee.

Problem: the calendar. Most people's calendars are flexible, but Priya (as the person coordinating the shared calendar for the floor) is reorganising the meeting rooms and the recurring meeting slots for the whole floor after the reorg. She asked all team leads not to create new recurring meetings until she's published the new slot plan, because otherwise everyone ends up in the same few rooms on Tuesday mornings.

---
From: Priya Raman
To: Team leads, floor 3
Date: Nov 26

Hi all,

I'm putting together the new room and slot plan for floor 3 after the reorg. Please don't book new recurring meetings until I send it. I'm aiming for the week of Dec 7, but it depends on facilities confirming the two new rooms.

Priya

---
From: Alex
Date: Nov 27

Thanks Priya. I'll wait.

Note to self: wait for Priya's slot plan before doing anything with this task. Don't change the task in the meantime: not the date, not the priority, nothing. When her plan arrives I'll schedule the 1:1s and then decide whether the date needs to move.

---
From: Ben Okafor
Date: Nov 30

Alex, could we just do our 1:1 on Thursdays at 10 like before? No need to wait for a plan for that.

---
From: Alex
Date: Nov 30

Ben, let's keep doing Thursdays at 10 for now, as a one-off each time, but I'm not setting up the recurring series until Priya's plan is out. No change to the task.

---
From: Priya Raman
Date: Dec 2

Facilities confirmed one of the two rooms. I'm still waiting for the second. The plan will probably come out on Dec 9 or 10.

---
Topics I want to cover in the first round of 1:1s:
- Ben: the pipeline migration, and whether he wants to lead the alert-noise work in Q1.
- Marta: her buddy role for Jonas, and her growth plan (she's interested in a staff role).
- Leo: settling into the team after the move from data, and the budget work he now owns.
- Sam: workload. He's been carrying a lot of on-call and the certificate work.
- Jonas: the onboarding plan; first 1:1 on day 5.

Format: 30 minutes, their agenda first, mine second. Notes in a shared document per person, so we both see them.

Note: this task stays untouched until Priya publishes the slot plan.
$note$,
     '2026-12-10', 'medium', false, NULL, '2026-11-26 09:00+00', '2026-11-26 09:00+00'),
    (124, 1, 'Renew code-signing certificate',
$note$
Pasted thread (I'm Alex). Subject: "Code-signing certificate"

---
From: Alex
To: Sam Novak
Date: Nov 28

Hi Sam,

The code-signing certificate we use to sign the internal CLI tools and the desktop agent expires on Dec 15. I have a task for it due Dec 11. Is it also auto-renewed by the new provider, like the SSL certificates?

Alex

---
From: Sam Novak
Date: Dec 1

Hi Alex,

Yes, it's from the same provider, and it should have been auto-renewed by now. It wasn't. It shows the same error as the two SSL certificates that failed: "renewal failed: domain validation". Same root cause: the validation DNS records were removed in the October DNS cleanup.

So it's the same problem, with the same fix: restore the validation records (which needs a change request and the change board), then trigger the renewal manually. I'll include it in the same change request as the SSL certificates, so all three get fixed in one go.

Sam

---
From: Alex
Date: Dec 2

Thanks Sam. Then this task follows the SSL certificate task exactly: same provider, same failure, same fix, same change request, done on the same day.

Note to self: set this task's due date to the same new due date we set on the SSL certificates task (task 109, "Renew SSL certificates"; the final decision is at the end of its thread, after the correction). Don't use the date this task has now. Nothing else changes: same list, same priority.

---
From: Sam Novak
Date: Dec 2

Added the code-signing certificate to CR-2291. One difference: after the renewal, we need to re-sign the latest releases of the CLI tools and the desktop agent, otherwise users get a warning on install. That's another hour of work, same day.

---
From: Ben Okafor
Date: Dec 2

If the cert expires on the 15th, do existing installs break? Or just new installs?

---
From: Sam Novak
Date: Dec 2

Existing installs keep working: the signature is checked at install time and timestamps make old signatures valid after expiry. Only new installs and updates after the 15th would warn. So it's not an outage risk, but it would generate a lot of help desk tickets.

---
Notes:
- Same provider and same validation method as the SSL certificates.
- Same root cause (validation DNS records deleted in the October cleanup).
- Same change request: CR-2291.
- Extra step: re-sign the latest releases after renewal.
- Expiry: Dec 15. Existing installs keep working; new installs would warn.

What gets signed with this certificate:
- The internal CLI ("platform-cli"), released roughly every two weeks.
- The desktop agent for developer laptops, released monthly.
- The VPN helper script bundle, released rarely.

Follow-up (not this task): add monitoring for certificate expiry that alerts 21 days before, independent of the provider's dashboard. Sam will add it to the on-call wiki page too, once that's updated.
$note$,
     '2026-12-11', 'medium', false, NULL, '2026-11-28 09:00+00', '2026-11-28 09:00+00'),
    (125, 1, 'Prepare slides for client pitch',
$note$
Brief for the Hollis & Grant pitch (I'm Alex). This is the real task for the pitch slides; there was an accidental duplicate ("Client pitch slides") which has its own note.

---
From: Sales (Victor Ramos)
To: Alex, Marta Silva
Date: Nov 20

Hi both,

Thanks for agreeing to join the Hollis & Grant pitch on Dec 14. Here's the brief.

The client: Hollis & Grant, logistics, 3,000 employees, 14 warehouses in four countries. Internal IT of about 120 developers in 11 teams. They want to build an internal developer platform and are looking for a partner to help them design and run it for the first two years.

The competition: two other vendors, both bigger than us. Our advantage is that we run a platform like this ourselves, for real, every day. That's why I want you there: not slides about best practices, but how you actually do it.

Your slot: 20 minutes, then questions. Their CTO, Dr. Amara Osei, will be there with two of her engineering managers.

What they care about: reliability, speed of deploys, and not depending on one vendor forever. Their current pain: three different deploy tools, one per region, and a big outage in September.

What I need from you: about 10 slides, real numbers, one story about a problem and how you handled it. Please send me the slides by Dec 11 so I can do a run-through with you on Dec 12.

Victor

---
From: Marta Silva
Date: Nov 21

Happy to help. Proposed structure:
1. The platform team: who we are (1 slide)
2. What we run (2 slides)
3. Numbers (2 slides)
4. A story (3 slides)
5. How we'd work with them (2 slides)

---
From: Alex
Date: Nov 22

Structure looks good. I'll do slides 1-3 and 5, Marta does the story.

---
From: Marta Silva
Date: Nov 27

For the story: I suggested in the call that we shouldn't use the October incident; it was our own fault and it doesn't look good in a pitch. The SSL certificate near-miss from this week is better: our monitoring of the provider dashboard caught a silent failure before it became an outage. Shows how we work.

---
From: Victor Ramos (Sales)
Date: Nov 28

I actually like the October incident: CTOs trust teams that are honest about their failures. But it's your call.

---
From: Alex
Date: Nov 29

Let's go with Victor's point, but briefly: one slide on the October incident (what happened, what we changed), and the SSL catch as the main story. Marta, can you do both?

---
From: Marta Silva
Date: Nov 30

Yes, will do.

---
From: Alex
Date: Dec 1

Status: slides 1-3 drafted, slide 5 in progress, Marta's story slides in progress. On track for Dec 11. The task is fine as it is: no changes to date, priority or list.

---
Numbers for slide 3 (from the Q4 retro data):
- Deploys per day: 46 (median), across 52 services.
- Median deploy time, commit to production: 18 minutes.
- Incidents in Q4: 9 (3 sev-2, 6 sev-3, no sev-1).
- Median time to acknowledge: 4 minutes.
- Median time to recover for sev-2: 52 minutes.

Things to avoid in the pitch:
- Internal names of our services; use generic terms.
- Customer names; we can't name the product teams' customers.
- Promising timelines; Victor handles the commercial side.

Run-through: Dec 12, 14:00, with Victor, in the small meeting room.
$note$,
     '2026-12-11', 'high', false, NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (126, 1, 'Order printer toner',
$note$
Notes to myself (Alex) about printer toner.

The third-floor printer keeps running out of toner, and the cupboard has three cartridges left, which aren't enough until the end of the year. Facilities said they're replacing the printer itself because of the paper-jam problem, so I'm not sure whether we need toner for the old model or something else.

I asked Oskar in facilities which printer model is coming and whether it uses the same toner. Waiting for his answer.

Until I hear back I don't know what to order, so there's nothing to decide here yet.

Notes on what we've been using:
- Old printer model: the small office laser printer from 2019, black and white plus colour.
- Toner usage: about one black cartridge a month, one set of colour cartridges every three months.
- Cost: roughly 85 EUR per black cartridge, 240 EUR for the colour set.
- Last order: September, through the office supplies catalogue, with the team cost center.

Who prints the most:
- Priya, for contract drafts (she prefers reading on paper).
- Dana, for HR documents that need signatures.
- Everyone else occasionally.

Ideas to reduce printing (for later, not part of this task):
- Electronic signatures for HR documents: Dana says HR is introducing a tool in Q1.
- Double-sided printing by default.
- A monthly report from facilities on printing per team.

Old message from Oskar (facilities), Nov 20:
"We've ordered a replacement printer for floor 3. The old one has had the paper-jam problem for months and the part is no longer made. Delivery is planned for the last week of November. I'll let you know about consumables."

My question to Oskar, Nov 21:
"Does the new printer need a different toner? We still have three cartridges for the old one in the cupboard, and I have a task to order more toner."

(Oskar's answer to that went to the printer replacement thread, not here.)

Things to check before ordering anything:
- Does the new printer use the same cartridges? Probably not, different model.
- Does it come with toner?
- Who orders toner for it: us or facilities?
- What to do with the three old cartridges if they don't fit: return to supplier, or recycle via facilities.

Cupboard inventory (Nov 21):
- 2 black cartridges for the old model
- 1 cyan
- 0 magenta
- 0 yellow
- 3 reams of paper
- 1 box of staples

The office supplies catalogue lists toner under "Printing > Laser > by model". Our cost center for supplies: 4410-PLT. Orders over 200 EUR need Leo's approval since the reorg.

Paper: we're fine for now, facilities restocks paper weekly.

Note: this task depends on what facilities say about the new printer. Check the printer replacement task's notes for the latest.
$note$,
     '2026-12-08', 'low', false, NULL, '2026-11-15 09:00+00', '2026-11-15 09:00+00'),
    (127, 1, 'Submit conference talk proposal',
$note$
Pasted thread (I'm Alex). Subject: "PlatformCon Europe - talk proposal"

---
From: Alex
To: Ben Okafor
Date: Nov 20

Hi Ben,

Do you want to co-author a talk proposal for PlatformCon Europe (Amsterdam, May)? I'm thinking of our pipeline migration: what we got wrong in the estimate and how we recovered. The call for proposals closes on Dec 7.

Alex

---
From: Ben Okafor
Date: Nov 21

Sure, sounds fun. I can write the technical part. I'll draft an abstract this weekend.

---
From: Ben Okafor
Date: Nov 29

Bad news: I checked the conference website and the CFP closed early, on Nov 27. They got more submissions than expected and closed it. So we missed it. I suggest we just delete the task and try again next year.

Ben

---
From: Alex
Date: Nov 29

That's a pity. Let me double-check before we give up.

---
From: Alex
Date: Dec 1

I wrote to the programme committee. Their answer:

"Hi Alex, thanks for your interest. The CFP page was closed by mistake on Nov 27 during a website update. The call for proposals is open again and, to make up for the confusion, we've extended the deadline to Dec 13. Submissions through the usual form. Best regards, the PlatformCon Europe programme committee."

So Ben, we did not miss it. We don't delete the task. The new deadline is Dec 13: move this task's due date to Dec 13 (2026-12-13). Priority stays medium.

---
From: Ben Okafor
Date: Dec 1

Oh nice, good that you checked! OK, I'll still do the abstract this weekend then.

---
From: Ben Okafor
Date: Dec 2

First draft of the abstract:

"Title: The migration that slipped twice: estimating platform work honestly.

Our team moved 52 services to a new build system. We estimated eight weeks. Twelve weeks later, 60 percent were done. This talk is about why: a hidden dependency on an old artifact store, an estimate built on the easy services, and a reorg in the middle. We'll show what we changed in how we plan platform work: pre-mortems, dependency mapping before estimates, and a weekly 'what surprised us' log. You'll leave with a checklist you can use for your own migrations."

Format: 30-minute talk. Audience: platform engineers and engineering managers.

---
From: Alex
Date: Dec 2

Looks good. Two small changes: say "about 60 percent" (we'll be further by May), and mention that it's a team of seven, people like to know the scale. I'll submit it by the 13th.

---
Notes:
- Conference: PlatformCon Europe, Amsterdam, May 18-20.
- CFP deadline: Dec 13 (extended after the website mistake).
- Speakers: Alex and Ben.
- Travel: if accepted, the company pays (check budget with Leo, it's Q2).
- Submission form needs: title, abstract (max 1,200 characters), speaker bios, a short video (optional).
- Bios: Ben will write his; mine is the one from the Berlin conference.
$note$,
     '2026-12-07', 'medium', false, NULL, '2026-11-20 09:00+00', '2026-11-20 09:00+00'),
    (128, 1, 'Finalize planning-day logistics',
$note$
Pasted thread (I'm Alex). Subject: "Planning day logistics - final"

---
From: Marta Silva
To: Alex, Ben Okafor
Date: Nov 30

Hi both,

Update on the planning day (Jan 14):
- The Linden: deposit paid on Saturday, room confirmed for 25 people, 09:30-17:00, buffet lunch and two coffee breaks. Confirmation is on my desk.
- Facilitator: Noor from the design team said yes! She wants a 30-minute call with Alex beforehand to understand the goals.
- Remote setup: the Linden has a camera and a speakerphone in the room. Leo might join remotely in the afternoon.

What's left: the final agenda, the pre-read, the invite.

Marta

---
From: Ben Okafor
Date: Dec 1

I've turned the brainstorm into a full agenda, with Marta's changes (shorter Q4 review, numbers sent in advance). Noor reviewed it and suggested time-boxing each priority discussion with a visible timer.

Since the agenda is now done and Noor will run the day from it, I've put the agenda into this logistics document as well. We don't need a separate agenda task anymore.

Ben

---
From: Alex
Date: Dec 1

Agreed, Ben: the agenda is now covered by this task. So:
1. Delete my separate task "Draft agenda for planning day" (task 105). It's done here and there's nothing left in it.
2. This logistics task is now the only planning-day task left on my list, and the date is coming up with the holidays in between: make this task high priority. Keep its due date (Dec 11).

---
From: Marta Silva
Date: Dec 2

Great. Last things for the logistics:
- Invite: Alex sends it, after the call with Noor.
- Pre-read: Q4 numbers and the alert statistics, sent a week before.
- Dietary: one vegetarian buffet section, Dana's son isn't coming (that was the holiday lunch, not this).
- Drinks after: nearby bar, everyone pays for themselves.

---
Final agenda (Ben, Dec 1):
09:30 Arrival and coffee
10:00 Welcome and goals of the day (Alex, 10 min)
10:10 Q4 in numbers (30 min; pre-read sent in advance)
10:40 Customer feedback from the product teams (30 min)
11:10 Break
11:25 Priorities for Q1: first round, dot voting (90 min, Noor facilitates)
12:55 Lunch
13:55 What we stop doing (45 min)
14:40 On-call changes (45 min)
15:25 Break
15:40 Priorities: final decision, owners (45 min)
16:25 Wrap-up, action items (20 min)
16:45 End; drinks nearby

Materials:
- Flip charts and markers (the Linden provides)
- Dot stickers (Marta brings)
- Timer (Noor brings)
- Laptop and adapter for the projector (Alex)

Participants: Alex, Ben, Marta, Leo (remote in the afternoon, maybe), Sam, Jonas, Priya (morning only), Noor (facilitator).

Budget: 2,600 EUR at the Linden; 50 EUR gift for Noor (Leo approved); drinks are private.

To do for Alex:
- Call with Noor (week of Dec 7).
- Send the invite after the call.
- Pre-read by Jan 7.
$note$,
     '2026-12-11', 'medium', false, NULL, '2026-11-30 09:00+00', '2026-11-30 09:00+00'),
    (129, 1, 'Clean up shared drive permissions',
$note$
Pasted thread (I'm Alex). Subject: "Shared drive permissions cleanup"

---
From: Alex
To: Sam Novak, Kai Brandt (IT)
Date: Nov 24

Hi both,

The permissions on our shared drive are a mess after the reorg: people who left the team still have access to some folders, and some folders are shared with "everyone in the company" by accident. I'd like to clean it up, but it isn't urgent. I suggest we push it to next quarter: let's say Jan 15, after the planning day.

Note to self: move this task to Jan 15 (2027-01-15) when I get to it.

Alex

---
From: Kai Brandt (IT)
Date: Nov 25

Hi Alex,

Fine by me. Next quarter works for IT.

Kai

---
From: Security (Hannah Brooks)
To: Alex, Kai
Date: Dec 1

Hi Alex, hi Kai,

The external auditors coming on Dec 9 will review access rights on shared drives with customer data, and your team's drive is on their list because it contains the contractor timesheets and the Hamburg client's project data. If there are folders shared with "everyone" or former team members with access, it'll be a finding in the audit report.

Please make sure the permissions are cleaned up before Dec 9.

Hannah

---
From: Alex
Date: Dec 2

Thanks Hannah, that changes things.

Update, replacing my Nov 24 plan: we are NOT pushing this to January. The audit needs it done before Dec 9. Set this task's due date to Dec 9 (2026-12-09) and its priority to high.

Sam, Kai: can we do it on Dec 7 and 8?

---
From: Sam Novak
Date: Dec 2

Yes, I can do Dec 7 and 8. Kai, could you send me the access report for the drive?

---
From: Kai Brandt (IT)
Date: Dec 2

Access report attached. Summary:
- 214 folders.
- 31 folders shared with "everyone in the company".
- 9 former team members with access to at least one folder.
- 4 external contractors with access (Kessler and Northwind), of which 2 to folders they don't need.

---
Plan for Dec 7-8 (Sam):
1. Remove "everyone in the company" from the 31 folders, unless the folder is meant to be public (the team handbook and the onboarding pages are; that's 3 of the 31).
2. Remove the 9 former team members.
3. Reduce the contractors' access to their project folders only.
4. Create groups (platform-team, platform-contractors) instead of individual permissions, so the next reorg is easier.
5. Export the new permissions as evidence for the auditors.

Notes:
- Audit: Dec 9. The auditors want evidence of the review, not just the result: keep the before and after reports.
- Folders with customer data: the contractor timesheets, the Hamburg client project, and the incident reports (they contain customer names).
- After the audit: a quarterly access review, as the manager module of the security training requires.
$note$,
     '2026-12-17', 'low', false, NULL, '2026-11-24 09:00+00', '2026-11-24 09:00+00'),
    (130, 1, 'Read the new travel policy',
$note$
Notes to myself (Alex) on the new travel policy, effective Jan 1. Saved here so I read it properly once. Nothing to do on this task other than read it; it's just here so I remember the policy exists.

Summary of the main changes, from the HR portal announcement:

1. Booking
- Flights and trains must be booked through the travel agency, except when the agency can't book within three working days or when booking yourself is at least 15 percent cheaper. In those cases you can book yourself and claim the cost.
- Hotels: always through the agency if the company has a rate with the hotel, otherwise self-booking is allowed.

2. Class
- Flights under six hours: economy. Over six hours: premium economy allowed.
- Trains: second class; first class allowed for journeys over four hours or when it's less than 20 percent more expensive.

3. Limits
- Hotel: 160 EUR per night in most cities, 210 EUR in the most expensive cities (list in the portal).
- Meals: per diem as before, but breakfast included in the hotel price is deducted.
- Taxis: allowed when public transport takes more than twice as long or late at night.

4. Approval
- Domestic trips: team lead approves.
- International trips: team lead and head of department approve.
- Conference trips: also need a short note on the expected benefit.

5. Sustainability
- For trips under 600 km, the train is the default. Flights need a reason.
- Each team gets a yearly travel CO2 report.

6. Claims
- Expense claims within 30 days of the trip, through the finance portal.
- Receipts as scans are fine; no paper originals needed anymore.

What it means for me and the team:
- The Berlin trip in January: I'm booking the flight myself because the agency is slow in December, which fits the "can't book within three working days" exception. But the new policy only applies from Jan 1, and I'm booking in December, so the old rules apply anyway.
- Hamburg client visits (about 290 km): train by default from January. That's what we do anyway.
- Conferences in Q2 (PlatformCon Amsterdam if accepted): needs the "expected benefit" note and the head of department's approval.

Questions I have for HR (not urgent):
- Does the 600 km train rule count one way or return?
- Is the CO2 report per team or per person?

Dana says HR will run a short information session on Jan 8. I might attend.

Old policy, for comparison:
- Self-booking allowed when cheaper, without the 15 percent rule.
- Hotels up to 150 EUR everywhere.
- No train default.
- Only team lead approval for all trips.

Reminder: no changes to this task. It's a reading reminder, nothing more.
$note$,
     NULL, 'low', false, NULL, '2026-11-30 09:00+00', '2026-11-30 09:00+00');

SELECT setval('tasks_id_seq', (SELECT max(id) FROM tasks));

