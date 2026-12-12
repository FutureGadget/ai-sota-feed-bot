---
title: "Token-confidence trajectories flag small-model hallucinations mid-generation at constant cost per token"
date: 2026-12-12
theme: hallucination-containment
evidence: [bcf854f4e5e5307b]
---
TrajECT reads three signals per generated token from a model under 7B parameters: entropy, maximum probability and entropy change. A small unidirectional recurrent model scores that sequence for factual hallucination.

- **Accuracy:** leave-one-dataset-out AUROC across six closed-book QA datasets is competitive with feature-rich white-box detectors.
- **Transfer:** it is a top performer among learned detectors when moved between two hallucination failure modes.
- **Cost:** the score updates in constant time per token, so it can flag a partial response.

It needs logit access, so it fits self-hosted small models on latency-bound paths, where a second judge call would cost more than the generation.
