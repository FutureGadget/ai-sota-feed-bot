---
slug: agent-skill-regressions
title: "Why do reusable skills sometimes make an agent worse?"
question: "Why do reusable skills sometimes make an agent worse?"
summary: "Grading a procedural skill by average task-success improvement hides its cost: the best-performing skills win mainly by regressing less on tasks the agent already solved, not by solving more — and most regressions trace to the skill changing behavior it was never meant to touch."
status: active
cluster: tool-use
updated: 2026-12-11
audience: "strong-software-engineer"
math_depth: ""
related_topics: [tool-use, agent-reliability]
related_playbook_cards: [pb-skills-regression-tax]
related_storylines: []
evidence:
  - id: regression-tax-2026-skills
    kind: benchmark-result
    title: "The Regression Tax: Decomposing Why Skills Help and Hurt LLM Agents"
    url: "http://arxiv.org/abs/2607.22520v1"
    sid: "89a606f362d88b4e"
    added: 2026-07-29
    note: "Nearly 6,000 runs across two office-automation benchmarks and three harness stacks, with and without a procedural skill. Splits outcomes into regressions (solved without the skill, failed with it) and residual failures. The best skills win mainly by regressing less. Names three regression causes: description osmosis, grounding displacement, verification displacement. Reports direction and mechanism, not per-mechanism percentages."
  - id: uber-2026-skill-evals-ablation
    kind: production-field-report
    title: "Uber Evals 1M Agent Skill Invocations a Month"
    url: "https://www.uber.com/us/en/blog/optimizing-ubers-agent-skills"
    sid: "ec0ca61f13f2fc36"
    added: 2026-12-04
    note: "Uber's marketplace holds over 5,000 skills with more than 1 million invocations in a month. Skills are tested by ablation: real prompts replayed with and without the skill, a blind judge picking the better answer, read against a per-skill noise band from identical runs. For a warehouse-query skill, sessions without it made 13% more tool calls, had six times the tool errors, took 31% longer, and lost 87% of comparisons. Uber also tests removing words. Company-reported."
  - id: evoskillqa-2026-regression-gated-skills
    kind: benchmark-result
    title: "EvoSkillQA: Failure-Driven, Regression-Gated Evolution of Web Question Answering Skill Libraries"
    url: "https://arxiv.org/abs/2612.13341"
    sid: "5ea55b863a6919e6"
    added: 2026-12-11
    note: "A 135-skill web-support library built from 1,275,341 Alibaba Cloud query occurrences. Each skill edit becomes an isolated candidate library version, replayed over target, held-out same-family, historical, cluster-adjacent and general cases before admission. Across 120 matched repair tasks and three seeds, target-only whole-skill rewriting repairs more triggers (96.67% vs 94.72%), while the gate raises overall replay pass from 88.35% to 94.05% and cuts historical regression from 10.58% to 5.10%."
  - id: skill-optimizers-2026-simple-rewriting
    kind: benchmark-result
    title: "Do Agents Need Optimized Skills? Simple Rewriting Beats Agentic Optimizers for Coding Agents"
    url: "https://arxiv.org/abs/2612.08318"
    sid: "817f9eaad50d8d1d"
    added: 2026-12-11
    note: "375 runs on four SkillsBench tasks with GPT-5.5, starting from an empty skill or one with an inserted wrong rule. Skills from two simple rewriters pass 93% and 83% of held-out tests; each of three agentic optimizers passes 53% and removes the wrong rule in at most 50% of affected runs, against 95% for rewriters. With no skill the agent passes 97%. Small scale: four tasks, three with held-out items."
  - id: assay-2026-harness-edit-testing
    kind: benchmark-result
    title: "ASSAY: Testing Harness Edits Where the Agent Fails"
    url: "https://arxiv.org/abs/2612.17171"
    sid: "52107001f738f1a8"
    added: 2026-12-11
    note: "Covers harness edits (prompts, tools, memory, control logic), not skills alone. Argues a passing rerun does not show an edit helped: it may pass with the original harness, or on a path where the edit never activates. ASSAY branches paired runs with and without the edit from the same execution state and keeps it only if it still helps on held-out states. Highest test score in all eight settings across four benchmarks, on average 5.6 points above the strongest baseline."
---

## Builder consequence
If you ship a procedural skill (a step-by-step playbook injected into an agent's context) and only track average task-success rate, you can ship a net regression without seeing it. A skill that fixes ten tasks and quietly breaks eight tasks the agent used to pass looks like a solid win on the aggregate number, but eight users just watched something that worked stop working.

## Short answer
Average success-rate improvement hides that skills cut both ways. Splitting outcomes into regressions (previously-passing tasks that now fail) and residual failures (tasks that never passed either way) shows the best skills mostly win by regressing less, not by solving more. Regressions cluster into three specific mechanisms, and the same three areas — procedural guidance, grounding, and verification — also explain most of what's left unsolved.

## Builder model
Treat a skill as a change to the agent's whole context, not a subroutine that only runs when invoked. A skill sitting in context can shift behavior on tasks that never call it, override how the agent reads its own inputs, and quietly turn off checks the agent would have run anyway. None of that shows up if you only measure "did the task pass," because a pass/fail count doesn't distinguish a task that was already broken from one your own change just broke.

## Mechanism
The useful move is to split every outcome change into a **regression** (solved
without the skill, failed with it) and a **residual failure** (failed either
way). That separates "the skill didn't help" from "the skill broke something
that worked". The Regression Tax study did this across nearly 6,000 runs and
found three mechanisms behind most regressions:

- **Skill description osmosis** — the skill's presence in context changes
  behavior even on turns where it is never invoked.
- **Grounding displacement** — the prescribed procedure overrides how the agent
  reads its actual inputs, so it follows the recipe instead of the evidence.
- **Verification displacement** — the procedure supplies its own sense of
  "done" and suppresses checks the agent would otherwise run.

**Ablation finds the skills that earn their context.** Uber replays real prompts with and without each heavily used skill and lets a blind judge pick the better answer, read against a noise band from two identical runs. The biggest wins came from skills that give the agent something it could not find itself, such as internal documents or a way to run warehouse queries. Uber also tests removing words, because more words can lower performance as models improve.

**A no-skill run is the baseline, and it can win.** In a 375-run SkillsBench study, GPT-5.5 with no skill passed 97% of held-out tests. Skills from one-shot rewrites passed 83% and 93%, and skills from agentic optimizers 53%.

**A skill edit changes shared state.** EvoSkillQA replays each candidate library version against historical and neighbouring cases before admitting it. Rewriting against the failing case alone repaired slightly more triggers (96.67% vs 94.72%), but the gate cut historical regression from 10.58% to 5.10%.

**A passing rerun is not proof.** ASSAY notes the rerun may pass without the edit, or on a path where the edit never activates, so it compares paired runs branched from the same state.

Residual failures show the same imbalance from the other side: skills
over-invest in procedural guidance, the stage least often at fault, and
under-support grounding and verification, where most remaining failures start.

## How to apply
- **Run the task with no skill first.** Report the no-skill and initial-skill pass rates beside the new skill's, and try one plain rewrite before an optimizer loop.
- **Score two numbers, not one.** Measure tasks newly solved and previously-passing tasks now failing separately; never collapse them into one success-rate delta.
- **Audit regressions for the three named modes.** Check for changed behavior on a turn that never invoked the skill (osmosis), overridden input reading (grounding displacement), or a suppressed output check (verification displacement) before rewriting the procedure.
- **Write grounding and verification steps as explicitly as the procedure.** If a skill spells out steps but leaves "check your inputs" and "check your output" implicit, it's the shape most likely to displace exactly those checks.
- **Ablate before you keep a skill.** Replay real prompts with and without it, judge blind, and measure how much two identical runs differ first; a win inside that band is noise.
- **Ablate words too.** Retest with parts of the skill removed after each model upgrade.
- **Run skill evals in a clean remote environment.** Uber's caught skills that depended on the author's file paths, cached documents, or OS tooling.
- **Gate every skill edit by replay.** A failure may propose an edit; only a replay over target, historical and neighbouring-skill cases admits it.

## Failure modes
- Grading a skill by aggregate success-rate improvement, which lets regressions on previously-solved tasks hide behind gains on new ones.
- Assuming a skill only affects behavior when the agent actually invokes it, missing osmosis effects from the skill merely being present in context.
- Treating every regression as a procedure-writing problem, when grounding and verification gaps cause most remaining failures.
- Tuning a skill for a task the model already solves with none.
- Reading a passing rerun as proof an edit worked, when it may pass without the edit or on a path where the edit never fires.
- Keeping a skill because it once helped; a newer model may do better without it.
- Shipping a skill update without re-running the agent's previously-passing task set, so a new regression ships silently.

## Related
See [tool use](/topic/tool-use) for the broader set of failure modes in connecting agents to real tools, and [agent reliability](/topic/agent-reliability) for why fluent, confident-looking output doesn't imply the agent's checks are still running.
