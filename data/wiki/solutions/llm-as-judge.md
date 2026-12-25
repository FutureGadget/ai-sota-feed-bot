---
slug: llm-as-judge
kind: solution
title: "LLM-as-judge: model-graded evaluation of traces and outputs"
area: evaluation
status: active
obstacles: [agent-evaluation]
related_storylines: []
evidence: []
updated: 2026-12-20
themes:
  - key: structured-verdicts
    title: From a 1-5 score to structured, trace-level verdicts
    summary: Judges now read whole trajectories and return categorized failures, run before release, or sit inside the agent loop as a grader.
  - key: cheaper-judges
    title: Making the judge cheap enough to run on every trace
    summary: Small fine-tuned judges, encoder classifiers, and shared-backbone heads cut judge cost and latency by one to two orders of magnitude.
  - key: trusting-the-judge
    title: Auditing the judge, the rubric, and whether you need one
    summary: Judges carry position, verbosity, language, and tone bias and flip verdicts between runs; weak prompt controls can help, but strong constraints may harm reasoning, so calibrate against human labels or use deterministic checks.
  - key: scoring-design
    title: "The rubric and scale are part of the judge"
    summary: Flipping score anchors, narrowing or shifting the scale, or small prompt edits move verdicts on unchanged criteria, and LLM-written rubrics can be wrong; fix the scheme and average both anchor directions.
  - key: correcting-judge-error
    title: Measuring judge error and correcting scores for it
    summary: One global judge accuracy does not transfer across agents, languages, or traffic slices; replay labeled decisions per slice and keep a small random human audit to correct scores.
---

## TL;DR
Use a model to grade a model: give an LLM the agent's output (or its full
trace) plus a rubric, and have it return a structured verdict. It scales the
judgment human raters can't keep up with — every production trace, every CI
run — and is the practical backbone of agent evaluation when answers are
open-ended.

## State of the art
The pattern has moved past "ask a model to rate 1–5". Current judges read the
**whole trace** and return categorized failures with causes, and they now run
in three places: offline over production traces, before release in simulated
deployment, and inside the agent loop as a grader that sends per-criterion
feedback back to the agent.

**Cost is the first lever teams pull.** A frontier judge over every trace is
too expensive, so teams fine-tune small open judges on their own failure
clusters (about 1/100th the cost) or swap the generative judge for encoder
classifiers that score many signals in one pass.

**Trust is the open problem.** Judges show position, verbosity, language,
self-preference, and tone bias that raw accuracy hides, even when grading
against an answer key, and zero-temperature judges still flip verdicts. One
controlled ranking study found weak prompt controls improved consistency
across tested models, while stronger constraints often hurt performance. The
working practice: validate the judge against held-out human labels, ensemble
cheap judges to cut false positives, and use a deterministic check instead of
a judge whenever the task allows one.

**One error rate does not transfer.** A judge threshold validated in one
language or on one agent can exceed its error target on another, and a single
global correction can reorder agent rankings. Re-validate per slice and keep a
small random human audit to correct the scores.

**The scoring scheme is part of the judge.** Reversing a rubric's anchors, or
narrowing or shifting its scale, moves verdicts on unchanged criteria, and an
LLM-written rubric can be wrong even when the judge is calibrated. Fix one
scale per project and average both anchor directions when the verdict
matters.

## Trade-offs
The judge is itself a non-deterministic model: it has biases (verbosity,
position, self-preference) and can be gamed. It needs its own validation
against human labels, or it just launders noise.

Cheap fine-tuned judges narrow the cost gap, but they can overfit to the trace
distribution they were trained on and miss novel failure modes. Ensembling
judge personas cuts false positives but multiplies judge calls per artifact.

LLM-as-judge works best with a rubric, a held-out human-labeled set, and a
need for explanations (which step failed) rather than one opaque score.

## Why it matters for platform engineers
This is what makes continuous agent eval affordable: a judge you can run in CI
and on live traffic to catch regressions a model upgrade or prompt change
introduces.

The cost knob — frontier judge, fine-tuned local judge, or encoder classifier —
is a real budget decision, and the judge itself becomes a dependency you must
monitor and re-validate like any other piece of infra. Pairs with
[agent benchmarks](/topic/agent-benchmarks) for the fixed-task side of
evaluation.
