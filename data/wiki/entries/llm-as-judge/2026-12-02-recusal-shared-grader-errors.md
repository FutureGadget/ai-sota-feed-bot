---
title: "Judges pass their errors to the models they teach; recusing related judges lifts human agreement 0.19 to 0.69"
date: 2026-12-02
theme: correcting-judge-error
evidence: [64bbae1c8d4a5337]
also: [agent-evaluation]
---
The paper argues that shared errors across models are made by answer keys, teachers, and graders, not by the models.

- Where 12 frontier models agree against MMLU's key, the key is wrong on **all 63** questions experts can settle.
- 142 public reward models err so alike they count as **2.6 independent** ones.
- Every LLM judge passed its errors to the reward models it taught, and judges favored their own makers' models on a public leaderboard.

**Recusal** grades each model only with judges unrelated to it, with relatedness inferred from judge agreement and no human labels. It raised rank correlation with the human order from **0.19 to 0.69**.

For builders: never let a judge grade outputs from its own model family or from models it distilled.
