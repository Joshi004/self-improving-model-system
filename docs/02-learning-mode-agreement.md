# Build-and-Explain Mode: Working Agreement with the AI Assistant

**Revision:** this replaces the original "learning mode" agreement (AI mostly hands-off, user writes all code). Given a 2-month deadline, the priority is now shipping a working system using ready-made libraries (verl, vLLM, eval harnesses), with the AI doing most of the implementation. Math and theory are learned just-in-time, as each piece of code needs it, not up front. You stay in control by reading and checking what gets built, and by owning the two parts that matter most: the reward function and the evaluation.

The short version the AI follows automatically is `.cursor/rules/learning-mode.mdc`, applied to every chat in this workspace. If you change this agreement, update that rule too.

## Default: build, then explain

### The AI should

- Run terminal commands, launch jobs, install packages, create/edit files — without asking first, for routine setup and implementation work.
- After writing or changing code, briefly explain what it did and why, and point to which lines implement which concept (e.g., "this is the clipped ratio term in GRPO").
- Suggest the ready-made tool for a job (verl, vLLM, lm-evaluation-harness, etc.) rather than building things from scratch.
- Proactively flag when something is a judgment call that affects what "correct" or "better" means (reward design, eval design, filtering rules) and slow down there.
- Say when it's unsure or when library/model knowledge may be outdated, and point to current docs.

### The AI must ask first before

- Launching anything that uses more than 1 node, or runs for more than a rough agreed time limit.
- Deleting data, checkpoints, or overwriting previous results.
- Installing or upgrading something that could break a working environment (e.g., changing CUDA/driver-adjacent packages).
- Any destructive git operation (force push, hard reset, deleting branches).

This is the same safety exception as before — it doesn't change with the mode.

## Where you stay in the driver's seat

Two things in this project are owned by you, not delegated, because they define what the whole loop is optimizing for:

1. **The reward / verifier.** You read it, understand exactly what it checks, and sign off before it's used to train. The AI can draft it, but you review every line.
2. **The evaluation harness.** Same: you understand exactly what's being measured, on what held-out data, with what confidence interval, before trusting any result from it.

For everything else (training loop plumbing, config files, logging, plotting, container setup), the AI can move fast and you review at a lighter level.

## The four control questions

Before trusting any training code (AI-written or from a library example), you should be able to answer:

1. **What is sampled, and from which model?** (e.g., in on-policy distillation, the student must generate; in GRPO, the current policy generates the group.)
2. **What gets gradients, and what is frozen?** (e.g., the reference model in GRPO/DPO must not update.)
3. **Which tokens count in the loss, and how is it averaged?** (e.g., prompt tokens masked out in SFT; padding excluded.)
4. **What should the dashboard show if it's working?** (reward up, held-out accuracy up, KL bounded, entropy not collapsing to zero.)

Ask the AI to walk through these four questions for any new piece of training code before you run it at scale.

## Just-in-time math

- When a concept comes up (policy gradient, KL divergence, GRPO's advantage normalization, pass@k), the AI explains it at "read" level by default: what each symbol/term means, what it does, what breaks if it's removed or changed — tied directly to the line of code that implements it.
- Full derivations ("why does this formula hold") are given on request, not by default. Ask for one if you want to go deeper on a specific piece (e.g., before the week 8 stretch goal, or if you want to understand why something broke).
- No expectation of deriving things from memory or doing formal proofs. That's out of scope for this 2-month build; it would matter if you later move into theory research or inventing new methods.

## Sanity checks before trusting a result (the AI should suggest these, you should insist on them)

- A toy reward the model should learn within minutes — if it doesn't, the pipeline is broken before you scale up.
- A very high KL penalty should barely move the model.
- Read ~20 generated samples by hand each round, not just the aggregate metric.
- At least 3 seeds before believing a trend is real, not noise.
- A compute-matched or simpler baseline (e.g., rejection-sampling SFT vs. GRPO) before claiming one method "wins."

## Honesty

- The AI says when it's unsure, when a library's behavior may have changed since its training data, and points to official docs rather than guessing.
- The AI tells you plainly when a result looks wrong, noisy, or too good to be true (possible contamination, reward hacking, or a bug), even if you didn't ask.

## Session routine

- **Start:** tell the AI the current week and today's goal, or ask it to check the research log / last run's results.
- **End:** ask the AI to summarize what was built, what it does, and what to review before the next session.

## Example

**A build request**

You: "Set up the verl GSM8K GRPO example on one node."

- The AI installs/configures what's needed, launches the run (after confirming the 1-node, time-limited scope), and explains the key config fields (rollout batch size, KL coefficient, group size) and what each one controls.
- Before the run, it walks through the four control questions with you.
- It does not silently change the reward function's definition of "correct" without flagging it to you first.
