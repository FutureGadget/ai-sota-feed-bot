---
title: "At equal token budget, agents that forward facts beat the vote by 31 points; an open blackboard scores 36.9%"
date: 2026-12-12
theme: when-it-pays
evidence: [3b891474f1ec041d]
---
A Hugging Face series on training swarms uses the equal-budget ladder from He et al.: a team must beat a single attempt, then a majority vote, then pass@n at the same generated-token budget.

On HiddenBench, where each agent holds different private facts:

- **Open blackboard:** 36.9%. Agents copied each other's wrong answers.
- **Fact forwarding:** 95.9%, 31 points above independent pass@n, at the cost of 6.2 independent attempts.
- **One agent with every fact:** 94.2%.

When all agents see the same information, debate, blackboard and coordinator setups scored at or below the token-matched vote (Qwen3.5-9B). Let agents talk only when evidence is split, and have the host reject posts that carry opinions instead of facts.
