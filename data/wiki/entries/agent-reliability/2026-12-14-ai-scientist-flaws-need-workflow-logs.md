---
title: "An auditor catches AI-scientist methodology flaws 53.7% of the time from the paper and 81.5% with run logs"
date: 2026-12-14
theme: verifying-the-work
evidence: [9b9e420c2d83ec78]
also: [agent-observability, agent-evaluation]
---
A PNAS study isolates four pitfalls in two open-source autonomous AI scientist systems: inappropriate benchmark selection, data leakage, metric misuse and post hoc selection bias. Controlled experiments found each one, and the final manuscripts did not show them.

- **Manuscript only:** an LLM auditor reading the finished paper detected the flaws with 53.7% accuracy, barely above chance.
- **With artifacts:** given time-stamped decision logs, intermediate outputs and generated code, accuracy rose to 81.5%.

This applies to any agent that reports on its own long-running work. A polished final report hides which runs were discarded and which metric was swapped. Keep the decision log and the code as review artifacts, and audit the process, not the write-up.
