---
title: "recall-eval scores memory tools on real coding-agent transcripts, with reply size next to recall"
date: 2026-12-09
theme: measuring-memory
evidence: [39b148bd8d8c4167]
also: [agent-benchmarks]
---
Hugging Face released recall-eval, 676 questions over real coding-agent sessions in English, Chinese and Portuguese. It exists because LongMemEval is built from chat histories, while coding sessions are mostly tool calls and tool results.

- **Metric:** an answer counts when one of the first 8 hits is a message listed in the gold set (`found@8`); later restatements in summaries or commit messages also count.
- **Anti-gaming:** questions are worded so they never match the answer verbatim, and the scorer reports median reply size, so dumping whole transcripts does not win.
- **Kit:** Parquet traces, a zero-dependency scorer and a single-message baseline.

Hugging Face's own tool, funes, was tuned on this set, so read its scores as home-field numbers.
