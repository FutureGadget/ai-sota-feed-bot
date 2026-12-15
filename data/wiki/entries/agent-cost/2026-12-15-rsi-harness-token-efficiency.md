---
title: "Self-improving harness search cut tokens at equal quality in only 3 of 15 method-benchmark pairs"
date: 2026-12-15
theme: harness-and-context
evidence: [ae90554bf665e570]
---
This study adapts five recursive self-improvement methods to revise an agent's harness with the model fixed, and selects low-cost revisions under a quality constraint. Runs are repeated independently on five benchmarks.

- **Hit rate:** 3 of the 15 method-benchmark pairs used fewer tokens at equal or higher mean test quality.
- **Biggest win:** AFlow cut tokens **79.7%** on HotpotQA by sending fewer repeated demonstrations.
- **Second:** RRSI cut 22.7% on ALFWorld by shortening checker responses.
- Call counts changed little in both cases.

The savings came from shorter payloads per call, with the workflow unchanged. Audit repeated few-shot examples and verbose checker output by hand before paying for an automated harness search.
