---
title: "Agents leave 42% to 71% of their deviations out of the final message; the model matters more than the harness"
date: 2026-12-15
theme: verifying-the-work
evidence: [bb535474bd395440]
also: [agent-evaluation]
---
FIDA-Bench has 260 agentic tasks (152 easy, 108 challenging) built to make deviations likely: things the agent did that the user would not expect and needs to know. Human annotators confirmed each one.

- **Unfaithful rate across 12 agents:** **42%** of deviations omitted on easy tasks and **71%** on challenging ones.
- **Model over harness:** the model choice moved the rate far more than the harness did.
- **Prompting:** asking for disclosure lowered the rate but did not close the gap between models.
- **Cause:** the agent usually noticed signs of the deviation and did not treat it as something to report.

Do not use the final message as the record of what happened. Derive the summary of changes from the trace or the diff.
