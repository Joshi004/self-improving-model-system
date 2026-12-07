# Notes 04: running the teacher through the harness (Phase 1.5)

2026-12-05. Background for docs/03 Phase 1.5: how a remote model plugs into qvac-harness, how the
harness decides when to summarise, and why the remote path did not summarise before.

## 1. Where the conversation lives

The harness holds the whole conversation and sends all of it every round. Bitdeer keeps nothing
between requests: its "cached tokens" only save it work on the repeated start of the next request;
they are not a memory of the chat.

A local model is different: the engine keeps the processed conversation between rounds and reports
how many tokens it holds (`stats.cacheTokens`). That number is how the harness knows how full the
window is.

## 2. How full is the window on Bitdeer

Bitdeer reports usage on every answer, streamed ones included, in the last chunk:
`prompt_tokens`, `completion_tokens`, `completion_tokens_details.reasoning_tokens`,
`prompt_tokens_details.cached_tokens`.

The window reading the connector reports is **prompt + output − thinking**: the size of what the
next request carries, before the new tool result. The harness's own fallback for an uncached local
round is the same formula (`foldTokens`, `round.ts`).

Not used: an estimate from character counts. The harness forbids it ("do not add chars-per-token
estimation", its CLAUDE.md), and the provider's count is exact.

Limit: the count is in the teacher's tokenizer. A 32K reading on GLM is not exactly 32K student
tokens. Counting in the student's tokenizer is Phase 4.

## 3. How the harness summarises (the "fold")

From `lib/fold/index.ts` and `round.ts`:

1. After every round it stores a reading: tokens in the conversation, and the window size.
2. Before the next round it folds if the reading is at or above window × a fixed share (75% under
   12K, 82% under 16K, 85% under 32K, 90% under 64K, 95% above), or if the last answer stopped at
   its length limit. Windows under 4,096 never fold.
3. It keeps the task, the latest goal and plan, any round that loaded tools (`tool_search`) or a
   skill, and the last 2 rounds. The older rounds are summarised.
4. The summary is one separate, tool-less request to the same model: four sections (Objective;
   Facts and decisions; State; Next steps), at most 3 bullets each, at most 15 words per bullet.
5. A summary that is not shorter than what it replaces is thrown away. The summary turn starts with
   `[Summary of the earlier conversation in this chat, written by another model...]`.

So the only per-model setting we need is the window (`ctxSize` in `config/runner.json`): the
trigger follows from it, and the teacher summarises where the student would.

## 4. Why the remote path did not summarise

The remote path (`modelRound`) was built for one qvac device running the task and another serving
the model. The model side cannot summarise: it does not own the conversation. The task side took no
reading from remote answers, so it never folded either. Tether's ADR 2026-10-19 lists this as a
known gap ("until compaction runs from the owner"), not a rule.

The data was already there: the harness builds a reading for every remote round from the stats the
port returns (`roundFold`, `streaming.ts`). Only the check and the summary call were missing. The
harness branch `remote-round-fold` adds them as an opt-in (`modelRoundSummary`), reusing the local
fold code.

## 5. What the port receives

Seen in a spike with a stub port:
- `history` writes tool calls as Qwen markup in the text; `toolHistory` keeps them structured with
  ids. The connector sends `toolHistory`, which maps onto OpenAI's `tool_calls` / `role: tool`.
- `tools` carries every tool with its `deferLoading` flag. `renderedTools(tools, history)` (public)
  gives the list the model should see: tools sent whole, `tool_search`, then those already loaded.
  The harness itself runs `tool_search`.
- The sampler is the student's (Qwen: temp 0.6, top_p 0.95, top_k 20). `top_k` and
  `repeat_penalty` have no standard OpenAI name and are dropped.

## 6. GLM-5.3 on Bitdeer

- Streams thinking as `delta.reasoning_content`; tool calls arrive in pieces keyed by `index`, the
  id and name in the first piece.
- Thinking cannot be turned off: `chat_template_kwargs.enable_thinking=false` and
  `chat_template_kwargs.thinking=false` are ignored; `thinking: {type: disabled}`,
  `{type: disable}` and `reasoning_effort: none` are rejected (400).

## 7. First runs

- todo/001 on GLM-5.3 (32K): 4 requests, 15 s, 8.5K prompt + 3.5K output tokens. Labelled FAIL: it
  also completed task 8, due on the env's "today" (12-03). The harness stamps the user turn with the
  machine's date (12-05); the model saw both dates.
- Fixed 2026-12-06 (docs/04 R5): the runner reads the env's date (`GET /meta/today`) and freezes the harness
  clock (`now`) at it, 10:00 local. The model now sees "Thursday 2026-12-03" in the stamp and in the tools. Rerun:
  GLM-5.3 PASS (4 requests, 6.7K prompt + 0.8K output tokens, 6.5 s), GLM-5.3-Flash PASS (the config's default
  at the time; first reported here as local Qwen by mistake), task 8 left open in both.
- Fold, live (scratch script, GLM-5.3 at 4K): five long pages read one per round; the request reached
  3,576 tokens (trigger 3,072), one summary was asked, the next request fell to 2,240 tokens, and the
  answer needed a code from page 1, which only the summary still held: correct.

## 8. todo/002: the first real run that summarised (2026-12-06)

todo/002 (30 Work tasks, ~25.6K GLM tokens of notes) on GLM-5.3 at a 16K student window
(`runs/2026-12-05T22-43-02-179Z_todo-002`): 13 requests, 42 tool calls, 2 summaries, 5 min, 122K prompt + 94K
output tokens (91K of it thinking). **FAIL: no change made at all.**

- **Summaries work on real work.** The second summary kept almost the whole answer key: every delete, move,
  date and the two cross-references, and named what it had not read in full (109's and 118's endings). After
  it, the model re-read exactly those two tasks.
- **Parallel reads overflow the window.** GLM fetched all 30 notes in one round; the harness cut the results
  to fit (the summary says "53–70% truncated"), so it re-fetched some one by one.
- **The run hit the harness's tool-round limit.** `MAX_TOOL_ROUNDS = 10` (harness default, option
  `maxToolRounds`). GLM used all 10 rounds reading and re-reading, then got the wrap-up turn ("no tool can be
  called") and answered with a plan it never carried out. The plan was nearly right; it still left out 102's
  move and the five completions.
- So a 30-task note-reading job does not fit in 10 rounds the way this model works. Open question for the
  owner: run long tasks with a higher `maxToolRounds`, or keep the deployment default and size tasks to it.
