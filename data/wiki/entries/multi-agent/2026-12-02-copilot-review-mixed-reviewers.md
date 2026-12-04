---
title: "GitHub Copilot code review mixes reviewers from different labs: recall rises at the same price"
date: 2026-12-02
theme: topology-and-roles
evidence: [86e212725e614ccf]
also: [agent-reliability, llm-as-judge]
---
GitHub reports that repeating one AI reviewer stops paying off after about three runs, while mixing models catches more. On its ReviewBench at **$3 per PR**, mixing GPT-6.1 Sol with Claude Opus 5.5 raised critical-bug recall from **61.3% to 66.2%** (vendor-reported).

Findings are merged by **voting** (dedupe, drop findings flagged by fewer than N reviewers) or by an **aggregator agent** that verifies and filters. The shipped tiers:

- Lite: 4 reviewers + voting, 69% precision / 57% recall, $0.19, 4 min median.
- Balanced: 3 reviewers + aggregator, 75% / 61%, $1.18.
- Max: 8 reviewers from three models, 73% / 67%, $7.90, ~20 min p90.

For builders: model diversity, not more samples of one model, is what widens a reviewer ensemble's coverage.
