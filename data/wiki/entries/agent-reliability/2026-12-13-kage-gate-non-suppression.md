---
title: "A non-suppression rule keeps LLM reviewers from clearing deterministic SAST findings"
date: 2026-12-13
theme: merge-gates
evidence: [5e79a149aea61add]
also: [prompt-injection]
---
Kage Gate treats the LLM reviewer as an untrusted coprocessor, never the policy enforcement point. Two mechanisms:

- **Sanitize first:** untrusted input is stripped before tokenization, so a payload wrapped in false authority never reaches the model.
- **Non-suppression:** model output cannot clear a deterministic SAST finding, even when an LLM quorum returns `NO_FINDINGS`.

On the author's 12-case adversarial suite (IDOR and balance TOCTOU flaws), the gate cut capitulation bypasses on known vulnerability classes to 0%. 16.67% of cases remain, on business-logic flaws SAST cannot see (author-reported, small suite). It runs locally or as a fail-closed GitHub Action with SARIF output.

The rule generalizes: model review may add findings, never remove a deterministic one.
