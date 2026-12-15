---
title: "RH-Spec keeps drafting agent actions while earlier ones verify, cutting latency 16.5-34%"
date: 2026-12-15
theme: less-work-per-step
evidence: [8fe10936aea51fcd]
also: [agent-planning]
---
Speculative planning drafts and executes several agent actions in parallel, but waits for the whole batch to verify before the next round. RH-Spec removes the rounds.

- **Rolling window:** a faster draft model keeps advancing through candidate actions, and the window resizes on recent verifier feedback.
- **Branch-list rescue:** each lookahead position holds alternative branches for quick recovery after a mismatch. A cost-aware bandit sets the branch budget.

Paper-reported: the lowest average normalized latency across four agent and model setups, **32.5%, 16.5%, 34.0% and 19.5%** below speculative planning with k=2.

The abstract does not report the extra draft tokens. Price those before adopting it: speculation buys latency with compute, and mismatched branches are wasted work.
