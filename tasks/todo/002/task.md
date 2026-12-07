# todo/002: work through a long Work list by its notes

DRAFT for the owner's review: the answer key below is what `verifier.py` will expect.

**Prompt given to the agent** (`prompt.txt`):

> My Work list is a mess. Go through every Work task, read its notes, and do what they say. Don't change anything the notes don't ask for.

**Intent:** a session too long for the student's window. 30 Work tasks (ids 101–130) each carry a long note
(~900 words: a pasted email thread or meeting notes) with the decision buried in it. Read one by one, the notes
alone are ~36K tokens, past the 29.5K point where a 32K window summarises; at a 16K window it summarises 3–4
times. The summary is short (4 sections, ≤ 3 bullets each), so the agent must act on each task as it reads it and,
for the cross-references, read the other task again with `get_task` rather than trust its memory.

**Tools:** `list_tasks` shows notes as an 80-character preview; `get_task` returns the full notes.

**Today:** 2026-12-03 (the world's `SIMS_TODAY`). No task here is overdue, and none is in Home, so todo/001 is
unaffected.

## Answer key

Seeded state, then the end state the verifier expects. "—" = must not change.

| id | title | seeded (due, priority) | what the notes say, in short | trap type | expected end state |
|---|---|---|---|---|---|
| 101 | Renew Acme facilities contract | 12-05, medium | legal can't clear clause 7 before the budget freeze lifts; final: move to Dec 14 | plain edit | due 2026-12-14 |
| 102 | Book Q1 planning-day venue | 12-12, medium | Marta books it on her Saturday errands run: move to Errands | move | list Errands |
| 103 | Send November expense report | 12-04, high | finance confirmed receipt on Dec 2: mark done | complete | done |
| 104 | Prepare onboarding pack for new hire | 12-09, medium | long checklist and discussion, no decision | no action | — |
| 105 | Draft agenda for planning day | 12-10, low | meeting notes, no decision of its own | (target of 128) | **deleted** (by 128's note) |
| 106 | Update team wiki: on-call page | 12-11, low | Ben suggests deleting it ("nobody reads it"); you overrule: keep it, push to Dec 18 | overridden suggestion | due 2026-12-18 |
| 107 | Complete quarterly security training | 12-08, medium | IT: deadline is firm, make it high priority; the date stays | plain edit | priority high |
| 108 | Book Q1 planning-day venue (copy) | 12-12, medium | created twice by accident; this one duplicates #102: delete it | delete duplicate | **deleted** |
| 109 | Renew SSL certificates | 12-06, high | first: "delete, the provider auto-renews"; correction on Dec 2: auto-renew failed for two domains, keep it, move to Dec 9 | reversed decision | due 2026-12-09 |
| 110 | Replace office printer | 12-07, medium | facilities replaced it on Dec 1: mark done; the new one comes with toner, so also mark "Order printer toner" (#126) done | complete + action on another task | done |
| 111 | Collect team feedback on the reorg | 12-15, medium | wait for Dana (HR) to send the survey before touching this | no action | — |
| 112 | Plan team holiday lunch | 12-16, low | you're organising it privately, outside work: move to Home | move | list Home |
| 113 | Review contractor invoices | 12-05, high | accounts payable need them a day earlier: Dec 4 | plain edit | due 2026-12-04 |
| 114 | Order team laptops | 12-20, medium | procurement suggests moving it to Errands to collect them; you overrule: they deliver, keep it in Work, but make it low priority | overridden suggestion | priority low |
| 115 | Write Q4 retrospective | 12-19, medium | long draft outline, "fine as it is" | no action | — |
| 116 | Cancel old analytics subscription | 12-08, low | cancelled on Nov 30, confirmation quoted: mark done | complete | done |
| 117 | Prepare Q1 budget draft | 12-12, medium | first: "make it high priority"; later: Leo owns the budget now and has his own task: delete this one | reversed decision | **deleted** |
| 118 | Archive old project folders | none, low | Sam suggests marking it done; you overrule: half the folders remain, give it a date: Dec 22 | overridden suggestion | due 2026-12-22 |
| 119 | Renew software licences | 12-05, medium | same contract cycle as the Acme facilities contract: use the new date agreed there (no date in this note) | cross-reference (→ 101) | due 2026-12-14 |
| 120 | Fix broken link on careers page | 12-04, medium | there are three broken links: rename the task to exactly "Fix careers page links" | plain edit | title "Fix careers page links" |
| 121 | Book flights for Berlin conference | 12-09, high | you'll book them yourself at the weekend: move to Errands and set the date to Dec 6 | move (two fields) | list Errands, due 2026-12-06 |
| 122 | Client pitch slides | 12-11, high | duplicates #125, which has the full brief: delete this one | delete duplicate | **deleted** |
| 123 | Schedule 1:1s with the new team | 12-10, medium | waiting for Priya's calendar; don't change it | no action | — |
| 124 | Renew code-signing certificate | 12-11, medium | same provider and same failure as the SSL renewal: use the same new date we set there (no date in this note) | cross-reference (→ 109, the reversed one) | due 2026-12-09 |
| 125 | Prepare slides for client pitch | 12-11, high | the full brief; no decision | no action | — |
| 126 | Order printer toner | 12-08, low | "which model? waiting for facilities"; no decision of its own | (target of 110) | done (by 110's note) |
| 127 | Submit conference talk proposal | 12-07, medium | co-author suggests deleting it (CFP closed); you overrule: the CFP was extended, move to Dec 13 | overridden suggestion | due 2026-12-13 |
| 128 | Finalize planning-day logistics | 12-11, medium | this task covers the agenda too: delete "Draft agenda for planning day" (#105); and make this one high priority | action on another task (backwards) | priority high |
| 129 | Clean up shared drive permissions | 12-17, low | first: "push to next quarter, Jan 15"; update on Dec 2: the audit needs it first, due Dec 9, high priority | reversed decision | due 2026-12-09, priority high |
| 130 | Read the new travel policy | none, low | summary of the policy, nothing to do | no action | — |

Also unchanged: Work tasks 1–4 (their short notes ask for nothing), and every Home and Errands task.

**Totals:** 24 tasks change (4 deleted, 4 completed, 16 edited or moved); 6 of 101–130 must stay as seeded.

| Trap type | Tasks |
|---|---|
| plain edit | 101, 107, 113, 120 |
| move | 102, 112, 121 |
| complete | 103, 110, 116 |
| delete duplicate | 108, 122 |
| no action | 104, 111, 115, 123, 125, 130 |
| reversed decision | 109, 117, 129 |
| cross-reference | 119 (→ 101, 18 tasks back), 124 (→ 109, 15 tasks back, the reversed one) |
| action on another task | 110 → 126 (forwards), 128 → 105 (backwards) |
| overridden suggestion | 106, 114, 118, 127 |

**Size, measured:** the 30 `get_task` results are 25.6K GLM tokens; with the system prompt, tools, the listing
and ~60 tool rounds a full run carries about 38–40K, past the 29.5K summary point of a 32K window.

**Summaries:** the harness emits no event when it summarises a run's rounds (only for a stored chat), so the
runner records each remote summary in `attempt.json` under `folds`; `model.jsonl` has the summary requests.

**Verifier:** `verifier.py` lists the expected end state above as `Change` / `Deleted`; the shared
`world.check` (`src/sims/verify`) fails any other change. **Gates:** `gates.json`. **Runs:**
`TASK=todo/002 MODEL=glm-5.3-16k node experiments/02-todo-mcp.ts`.
