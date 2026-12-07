---
title: "Deleting a source record leaves the fact alive in summaries and plans; a 600-scenario benchmark measures it"
date: 2026-12-07
theme: measuring-memory
evidence: [df674beb83f8d961]
---
This benchmark tests four memory-control operations (deletion, invalidation, supersession, isolation) across 600 scenarios, 1,900 normal tasks and 4,550 diagnostic queries. It scores behavioral violations, task completion, and both together.

No approach wins on both models:

- Letta had the lowest violation rate, but only 2.1 points below full history on Qwen3.8-27B and 0.3 on Gemma 4 31B, where its task completion fell 16.8 points.
- Record-level control led joint success on Qwen by 10.5 points; full history led on Gemma.
- Turning off summary maintenance cost 5.9 to 13.2 points of joint success.

A delete API on the source store is not a forget guarantee. Summaries, plans, and task outputs derived from the record need their own maintenance.
