---
title: "Only 44% of benchmarks separate the top ten models reliably"
date: 2026-12-09
theme: trusting-the-score
evidence: [8e5c346e650ac08c]
also: [agent-evaluation]
---
A study of 127 benchmarks applies Generalizability Theory to split score variation into model signal and measurement error.

- **Reliability falls as models converge:** among benchmarks with enough models, only 44% reach G >= 0.9 for comparisons among the top ten.
- **Ranking is not prediction:** a reliable aggregate ranking can still say little about performance on a small number of new, similar tasks.
- **Cheaper subsets:** picking 10% of items using weaker models, then applying them to stronger ones, beat random selection on relative reliability in 46 of 51 settings.

The tooling also says where extra effort pays: more tasks, repeated runs, or better judging. Run it on your own eval before trusting a gap between two close candidates.
