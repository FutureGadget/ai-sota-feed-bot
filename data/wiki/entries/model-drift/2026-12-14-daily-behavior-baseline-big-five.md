---
title: "Google Cloud's drift check: score agents daily on fixed ambiguous prompts against a Big Five behavior baseline"
date: 2026-12-14
theme: drift-tooling
evidence: [a04f4219c2109f7f]
also: [version-pinning]
---
Providers can change weights, safety classifiers and default guardrails without changing the version identifier, so a pinned model can start refusing valid security analysis overnight with no repo change and clean logs.

Google Cloud's guide proposes a daily behavioral check:

- **Rubric:** score responses on the Big Five traits. A jump in agreeableness means the agent stops pushing back. A jump in openness means it accepts untrusted input more easily.
- **Probe set:** the same ambiguous, high-stakes prompts every morning, such as a borderline security flag or a contradictory request.
- **Baseline:** record scores while the pipeline is healthy, re-test daily, and alert on a shift before real workloads run.

The guide reports no detection results. The useful part is separating base-model behavior from your instruction layer.
