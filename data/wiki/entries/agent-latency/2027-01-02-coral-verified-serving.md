---
title: "Coral formally verifies the host serving layer, where 71% of wrong-output fixes land"
date: 2027-01-02
theme: engine-architecture
evidence: [d5187361ef96979f]
---
The Coral authors (UW Syfi) report that 300 of 422 merged wrong-output fixes (71%) in vLLM and SGLang sat in host serving logic, not kernels. They classified 5,916 bug-template issues from December 2025 to November 2026.

Coral proves in Verus that the host control plane runs each model against its reference computation graph. It makes no claim of determinism, bit-exactness or a numerical error bound. The authors report 1.03x to 1.31x vLLM 0.34.0 output throughput on H100 and 1.07x to 1.64x on MI210, but Qwen 3.6 FP8 median time-to-first-token trails vLLM at 8 to 32 users. The proof code is about 2.7x the executable code (self-reported).

For builders: wrong outputs often come from scheduler and host logic, so test that layer when you change engines.
