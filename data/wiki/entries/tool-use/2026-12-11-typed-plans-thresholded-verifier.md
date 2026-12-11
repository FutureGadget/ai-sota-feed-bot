---
title: "A 4B planner with typed plans and a thresholded verifier matches GPT-4o plus reviewer at 9.5x fewer calls"
date: 2026-12-11
theme: guarding-the-call
evidence: [50cd1b2716305b77]
also: [agent-cost]
---
A large reviewer model on every provisional tool call is costly, and the reviewer can break a correct plan. In this design a Qwen3-4B planner writes a typed intermediate representation with explicit data references, return types and a safe/danger tag. A decision-only verifier (JEV) returns label probabilities under a fixed threshold, screening the plan before execution and each step after. A 27B editor and judge run only when it flags a problem.

On BFCL Non-Live against GPT-4o with an o3-mini reviewer (author-reported):

- **Relevance:** 91.2 vs. 91.8.
- **Reviewer calls:** 9.5x fewer.
- **Harm from review:** 0.6% vs. 11.7%.

For builders: gate the expensive reviewer behind a cheap thresholded screen, and count how often review breaks a correct call.
