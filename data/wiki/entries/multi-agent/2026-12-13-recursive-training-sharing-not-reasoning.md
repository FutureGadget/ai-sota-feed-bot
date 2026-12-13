---
title: "Training agent groups on their own verified discussions fixes fact sharing, not reasoning"
date: 2026-12-13
theme: shared-context
evidence: [74d99efa086f3905]
---
A replication of recursive collective intelligence training used a 4B model with low-rank adapters on one consumer GPU: four generations, two lineages, 7,326 runs on tasks where each agent holds private facts.

- **Sharing:** runs in which every private fact was stated rose from 0 to about **0.86**.
- **Accuracy:** group accuracy reached 0.80 after one generation and gained 0.03 over the next three.
- **Ceiling:** an agent given every fact scored 0.84 to 0.89 in every generation. That caps group accuracy at 0.86 to 0.87.

One generation of training was worth about two extra copies of every fact. When a group underperforms, measure whether facts reach every agent first. Past that, the base model's reasoning is the limit.
