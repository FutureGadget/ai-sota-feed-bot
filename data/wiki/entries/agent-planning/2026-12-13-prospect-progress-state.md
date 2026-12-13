---
title: "ProSPECT checks each action against an external progress state and returns localized feedback"
date: 2026-12-13
theme: verify-and-replan
evidence: [bdbde54ac7c72f7e]
---
Supervision by final outcome or explicit error detection cannot tell whether an intermediate action advanced the task, so small deviations grow into failures. ProSPECT keeps a progress state outside the actor and checks consistency before and after each action: does it establish new task-relevant facts backed by environment evidence, satisfy constraints, and preserve earlier progress?

- **Checks:** rule-based risk screening plus a structured LLM verifier.
- **Recovery:** on an inconsistency the original agent gets localized feedback and corrects its next steps. No recovery agent, no full replan.

The authors report better long-horizon reliability on WebShop, τ²-bench and AppWorld with limited overhead; the evidence here carries no figures. ProSPECT-Diag, a benchmark for first-error localization, is released.
