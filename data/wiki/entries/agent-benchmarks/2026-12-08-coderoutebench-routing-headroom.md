---
title: "A cheaper model is acceptable on 89% of enterprise coding requests, but routers capture about half the saving"
date: 2026-12-08
theme: domain-suites
evidence: [10b51c79e3647c95]
also: [agent-cost]
---
CodeRouteBench scores the routing decision, not the model. It holds 2,000 anonymized enterprise coding requests, each with responses from one reference and five cheaper candidate models, judged for substitutability with category-specific rubrics. The judgments agree with human annotators 91.7% of the time (Cohen's kappa 0.807).

The headroom is large and mostly unclaimed:

- At least one cheaper candidate was acceptable for 89.2% of requests.
- A zero-violation oracle saves 82.24% of reference-model cost.
- The strongest learned router saves 46% at a 10% violation budget.

A few structured task fields routed as well as text embeddings, so richer request representations added no signal. The remaining gap is information the request alone does not carry.
