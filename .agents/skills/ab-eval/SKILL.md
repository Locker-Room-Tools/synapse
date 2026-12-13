---
name: ab-eval
description: Run a blinded A/B evaluation of a Synapse navigation or instruction change before shipping it. Use when asked to evaluate, compare, or validate a change to orientation, inspection, budgets, instructions, or the managed skill against a baseline.
---

# Blinded A/B evaluation

Navigation-quality changes ship only on evaluation evidence, not on plausibility. This skill
encodes the process refined across iterations 7.x — including the failures that shaped it.

## 1. Build the arms

- Run baseline and candidate side by side from the same frozen inputs. Use separate
  environments for runtime changes or a paired gateway for pure response projections.
  Change one variable per ablation so the result can be attributed to it.
- Instruction-text changes are ablated the same way as code changes. Lesson on record: a
  plausible-sounding skill-instruction sentence that "obviously helped" failed its blinded
  ablation and was reverted. Plausibility is not evidence.

## 2. Harness

- Default runner: isolated Codex agents. Use GPT-6.2 Sol with high reasoning for
  both solver arms and a separate GPT-6.1 Terra agent with xhigh reasoning for blind
  judging. Start each with no inherited conversation. Record exact model IDs and effort.
  Keep them fixed within an experiment. If unavailable, select a supported pair before
  starting a fresh block and report the change separately. No Claude login is needed.
- Follow [the Codex protocol](../../../research/benchmarks/CODEX_AB.md) for frozen
  navigation sessions, scoring, and replay checks. Adapt the tasks and gateway to the
  capability under test. The older Claude transcript tools reproduce historical work only.
- Use the self-contained, launch-safe harness pattern: the harness carries its own task set,
  workspace setup, and transcript capture, and must pass its own self-test suite before any
  paid run — a broken harness discovered mid-run wastes the whole run.
- Scoring is a blind judge: it scores transcripts for task accuracy without knowing which arm
  produced them. Arm identity is joined to scores only after judging.
- Task sets must exercise real navigation work (multi-file architecture, flow, impact
  questions), not lookups that any grep answers.

## 3. Metrics

Collect per arm, per task:

- task accuracy (blind-judge score)
- total tokens consumed when the runtime reports usage. Otherwise count requests,
  replies, and submitted answers separately with the same tokenizer. Label the sum
  as visible exchange tokens and state exclusions
- request count — truncation-driven request inflation is a decisive failure signal on its own
  (a run that "wins" on response size but doubles requests is a loss)
- bootstrap/write success where the change touches workspace initialization

## 4. Decision rule

- Ship on a blinded win, or on neutral results with a clear mechanistic rationale for the
  change.
- INCONCLUSIVE (mixed signs, e.g. accuracy down while a secondary metric improves) means
  **diagnose before rerunning** — read the losing transcripts, form a hypothesis, adjust one
  variable. Never rerun unchanged hoping for better variance.
- A loss reverts the change; record the result and the diagnosis so the next iteration starts
  from evidence.

## 5. Hygiene

- Run artifacts (transcripts, scores, harness state) stay out of the repo — never commit `.ai/`
  or evaluation output.
- Record the outcome (win/loss/inconclusive, metric deltas, diagnosis) durably: in the PR
  description of the change under test, or the iteration notes if no PR exists yet.
