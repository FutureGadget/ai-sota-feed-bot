---
title: "SSGM gates memory writes and scopes reads, and finds unsafe admission comes from mis-recovered provenance"
date: 2026-12-15
theme: memory-integrity
evidence: [8db1581d241bfe14]
---
Stability and Safety Governed Memory adds four controls to a persistent store: gated writes, scoped reads, contradiction quarantine and ledger-grounded repair. Its protocol scores governance, raw-to-record induction, provenance stress and ordinary memory utility separately.

Paper-reported:

- **With trusted structured control fields:** 0% observed risky-write acceptance and leakage across three 500-scenario resamples, with 99.63-100% of benign writes accepted.
- **Utility cost:** 0.10 percentage points on a LongMemEval proxy with Qwen3.5-9B.
- **Weak point:** on raw inputs, errors in recovering keys and provenance were the main source of unsafe admission.

The gate is only as good as the metadata it reads. Have the harness set who wrote a memory and its scope. Do not let a model infer them from text.
