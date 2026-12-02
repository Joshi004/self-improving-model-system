# Self-Improving LLM System: Roadmap and Timeline (2-Month Practical Plan)

Based on: Yang et al., "Self-Improvement of Large Language Models: A Technical Overview and Future Outlook" (TMLR, 2026). The PDF `2603.25681v3.pdf` is in this folder. Section numbers below (§) refer to that paper.

Working style: build-and-explain. See `02-learning-mode-agreement.md`.

**Revision history:** this replaces the original 25-week, derivation-first plan. That plan is still useful background; see "What changed and why" below.

## Summary

- **Time budget:** every day, as much time as you can give, aiming to move fast.
- **Compute:** 10 nodes × 8 H100 GPUs (80 GPUs).
- **Duration: 9 weeks, Monday 30 November 2026 to Sunday 31 January 2027.**
- **Scope:** one domain (math with checkable answers), one model family (1.5B, then 7B), one core algorithm (GRPO via verl), all five stages of the paper's loop in a simple form.
- **Approach:** use ready-made libraries (verl, vLLM, an eval harness) and let the AI write most of the code. You review it, run the sanity checks, and own the reward function and the evaluation. You learn the math as it comes up, not up front.

## What changed and why

The original plan budgeted ~25 weeks and front-loaded two weeks of derivations (policy gradient, DPO, GRPO) before any code. Given a 2-month deadline and a decision to let the AI write most of the implementation, that sequencing no longer fits:

- **Dropped from scope:** DPO and self-rewarding (Phase 3 of the old plan), multi-node scale-out as its own phase (folded into weeks 5–6), the original-research phase, training at 14B+.
- **Kept, compressed:** GRPO, the five-stage loop, failure-mode analysis (reward hacking, diversity collapse), an evaluation harness with confidence intervals.
- **Changed:** math is learned just-in-time, when a specific piece of code needs it, not as a dedicated up-front phase. You read objectives at the level needed to catch bugs and set configs sensibly (see `02-learning-mode-agreement.md`), not at the level of deriving them from scratch.

If you finish early, the dropped items (DPO, self-generated problems, scaling to 14B, a written-up original experiment) are the natural next steps, in that order.

## Assumptions

- The nodes are dedicated to you, connected by a fast interconnect, with shared storage. If any of this isn't true, week 1 and weeks 5–6 will take longer.
- A job scheduler (Slurm, Kubernetes, or Ray directly) is available, or gets set up in week 1.
- verl, vLLM, and the eval tools named below are current as of late 2025/2026 common practice. Check their docs for the latest recommended versions before installing, since I may not have the newest release details.

## Definition of done (for this 9-week scope)

1. A 7B model improves on held-out GSM8K/MATH over at least 3 rounds of the loop, with no human-labelled training data, by more than the measured run-to-run noise (3 seeds).
2. All five stages from the paper exist, in simple form: data acquisition (sampling + optional self-generated problems), data selection (difficulty filter + dedup), model optimization (GRPO), inference refinement (majority voting), autonomous evaluation (held-out set + health dashboard).
3. You've deliberately produced and documented at least one failure mode from §7 (reward hacking via a weakened verifier, or diversity collapse).
4. You can look at the GRPO loss in the verl code and the eval/reward code, and explain what each part does, what's sampled from where, and what breaks if a term is removed (see the four control questions in `02-learning-mode-agreement.md`).
5. A short written summary of what you tried, what worked, what didn't, and plots with confidence intervals.

Deliberately not required: deriving any loss from scratch, proofs, training above 7B, a submittable research paper.

## Timeline at a glance

| Week | Dates | Focus | GPUs |
|---|---|---|---|
| 1 | 30 Nov – 6 Dec 2026 | Environment + baseline eval | 1 GPU → 1 node |
| 2 | 7 – 13 Dec 2026 | First verl training run (GRPO example), rejection-sampling SFT baseline | 1 node |
| 3 | 14 – 20 Dec 2026 | Sanity checks, reward-hacking demo, multi-seed noise estimate | 1 node, 3 parallel seeds |
| 4 | 21 – 27 Dec 2026 | Build the full loop script (sample → filter → train → eval → log), 3 rounds at 1.5B | 1 node |
| 5 | 28 Dec 2026 – 3 Jan 2027 | Scale to 7B across multiple nodes | 2–4 nodes |
| 6 | 4 – 10 Jan 2027 | Run the 7B loop for 3–5 rounds × 3 seeds, add majority voting | 2–4 nodes, parallel seeds |
| 7 | 11 – 17 Jan 2027 | Ablations (with/without difficulty filter, GRPO vs. rejection SFT), build health dashboard | up to full cluster |
| 8 | 18 – 24 Jan 2027 | Stretch: self-generated problems, or more rounds/seeds if behind | up to full cluster |
| 9 | 25 – 31 Jan 2027 | Write-up, repo cleanup | minimal |

Weeks 4 and 5 span the holidays; expect slippage there first.

## Tooling (ready-made, not built from scratch)

- **Training: [verl](https://github.com/volcengine/verl).** Has GRPO and an SFT trainer built in, plus a GSM8K example to start from. Uses Ray for multi-node orchestration.
- **Sampling/serving: vLLM.** You already know this.
- **Evaluation:** a standard harness (lm-evaluation-harness or LightEval) for benchmark-style scoring, plus a small custom script using a math answer checker (e.g., Hugging Face's `math-verify`) so you control exactly how "correct" is defined — this part you own and read carefully, not just run.
- **Tracking:** W&B (or similar) for every run; a dated research log for your own notes.
- **Containers:** pin all library versions (verl, vLLM, torch, CUDA/NCCL) in one image before scaling past 1 GPU.

## Week-by-week detail

### Week 1: Environment and baseline (30 Nov – 6 Dec)
- Build the container image with pinned versions.
- Get vLLM serving a 1.5B model on 1 GPU, then confirm it works on 1 full node.
- Baseline pass@1 and pass@k (with confidence intervals, via the Chen et al. 2021 unbiased estimator) on GSM8K and MATH-500, for the un-trained 1.5B model.
- **Exit check:** baseline numbers recorded with CIs; eval reruns to the same numbers (or you understand why not).

### Week 2: First training run (7 – 13 Dec)
- Run verl's GSM8K GRPO example end to end, unmodified, on 1 node, to confirm the whole stack works.
- Separately, implement one round of rejection-sampling SFT (sample many, keep verified-correct, SFT) as a simpler baseline to compare against later.
- **Exit check:** both runs complete and produce a checkpoint; you can point to the reward function and say exactly what it checks.

### Week 3: Make sure training is real, not just running (14 – 20 Dec)
- Sanity tests: a toy reward the model should learn within minutes (e.g., always answering in a fixed format); a very high KL penalty that should barely move the model; read ~20 generated samples by hand.
- Deliberately weaken the verifier (e.g., loose string match instead of exact numeric check) and document the reward-hacking behavior that results (§7.3).
- Run 3 seeds of the same config in parallel to measure run-to-run noise before trusting any single number.
- **Exit check:** you have a documented reward-hacking example and a noise estimate (e.g., accuracy ± std across seeds).

### Week 4: The full loop, small scale (21 – 27 Dec)
- Script the loop: sample from current policy → filter (keep problems solved sometimes but not always; dedupe) → GRPO update → evaluate on held-out set → log health metrics (reward, held-out accuracy, output length, entropy, KL from reference).
- Run 3 rounds at 1.5B.
- **Exit check:** held-out accuracy trend across 3 rounds, plotted against the noise band from week 3.

### Week 5: Scale to 7B (28 Dec – 3 Jan)
- Move the same loop to 7B using verl's multi-node Ray setup across 2–4 nodes.
- Estimate memory before launching (rough rule: ~16 bytes/param for full fine-tuning with Adam in mixed precision, plus rollout engine and reference model overhead for RL), and compare to what you actually see.
- **Exit check:** one successful 7B round across multiple nodes; you can kill and resume a job from checkpoint.

### Week 6: Full 7B loop (4 – 10 Jan)
- Run 3–5 rounds × 3 seeds at 7B.
- Add majority voting at evaluation time as the inference-refinement stage (§5).
- **Exit check:** definition-of-done item 1.

### Week 7: Ablations and dashboard (11 – 17 Jan)
- Compare: with vs. without the difficulty filter; GRPO vs. rejection-sampling SFT; with vs. without majority voting.
- Build the health dashboard (reward, accuracy, KL, entropy, length, train-reward-vs-held-out-accuracy gap) across all runs so far.
- **Exit check:** definition-of-done items 2 and 3.

### Week 8: Stretch goal or buffer (18 – 24 Jan)
- If on schedule: try self-generated problems, one model role proposing and another solving (R-Zero / Absolute Zero style, §4.3), using majority-vote or execution-based labeling since there's no answer key.
- If behind: use this week to finish weeks 4–7 properly (more seeds, more rounds, cleaner ablations). Catching up beats adding scope.

### Week 9: Write-up (25 – 31 Jan)
- Short report: what you tried, what worked, what didn't, plots with CIs, the reward-hacking example, repo cleanup, and a list of what you'd do next (DPO, self-generated data at scale, larger models, a real original experiment).

## Cluster guardrails (unchanged from before)

- New code: 1 GPU, tiny model, tiny dataset first. Scale to 1 node, then multiple nodes, only after it works.
- Every job: a time limit, and checkpointing.
- Every run: log git commit, config, and container version.
- Checkpoint retention: keep weights every round; keep optimizer state only for the latest (7B weights in bf16 ≈ 14 GB; with optimizer state ≈ 110 GB).
- Prefer many parallel small runs (seeds × configs) over one large run, except in weeks 5–8 where the 7B/multi-node runs are the point.

## Reading, just-in-time (not up front)

Read each item only when you're about to build or debug the corresponding piece. See `02-learning-mode-agreement.md` for how deep to go.

| When | Read |
|---|---|
| Week 1 | Chen et al. (2021) for pass@k. Survey §6, §7.5 (evaluation bottlenecks). |
| Week 2 | STaR (Zelikman et al., 2022). Survey §4.3.4. verl's GRPO example docs. |
| Week 3 | Survey §7.3 (reward hacking, optimization-driven failures). |
| Week 4–6 | DeepSeekMath (Shao et al., 2024), the GRPO section — read it as "what does each term do," not as a derivation exercise. Survey §4.3, §3 (data selection). |
| Week 5 | verl/Ray multi-node docs (check current versions). |
| Week 7 | Survey §7.1 (data autophagy, diversity decay). |
| Week 8 | R-Zero / Absolute Zero (cited in survey §4.3). |

Full reading list and the derivation-first path (for later, if you continue past week 9) remains in the paper's own repository: https://github.com/Zesearch/self-improvement-llm
