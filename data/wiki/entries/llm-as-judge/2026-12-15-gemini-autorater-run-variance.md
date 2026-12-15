---
title: "Google's no-rubric AutoRater caught 13 to 18 of 19 broken sessions across three identical runs"
date: 2026-12-15
theme: trusting-the-judge
evidence: [e7fba960c51a2195]
also: [agent-evaluation]
---
Google tested its built-in task-success AutoRater, a judge that writes its own checklist per conversation, on 24 simulated checkout sessions from the ADK `travel-concierge` sample. Hand review found 19 with at least one failure.

With no setup, three back-to-back runs caught **13 to 18 of the 19**. Google's advice: use the generic judge to triage simulations and live traffic, and pair it with domain-tuned graders before hill-climbing fixes, because an eval that shifts across reruns keeps bad fixes and drops good ones.

The Evaluation Service adds `StepBasedLLMMetric` for multi-agent traces: one metric filters unrelated sub-agents in Python, chains judge steps, and combines rubric votes in code.

Rerun a judge on a hand-labelled set before trusting its deltas.
