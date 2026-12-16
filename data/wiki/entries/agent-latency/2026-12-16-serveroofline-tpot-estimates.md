---
title: "One short run on the target GPU cuts LLM latency-estimate error below 7% on NVIDIA hardware"
date: 2026-12-16
theme: day-0-support
evidence: [f476cf28aa602ec0]
---
Choosing serving hardware needs latency estimates for unmeasured GPUs and models. The authors predict time per output token with a roofline bound from public specs plus learned corrections, trained on 3,286 InferenceX runs and tested blind on their own runs across eleven GPUs.

- **Near the training data:** learned methods have 11.7 to 12.4% median error, against 68.5% for the bound alone.
- **Away from it:** corrections trained on InferenceX overestimate latency on about nine runs in ten, because InferenceX mostly serves large models on four or eight GPUs.
- **One measured run:** rescaling the bound gives under 7% median error in every blind NVIDIA test, and 21.7 to 23.3% on AMD MI350X.

Public benchmark data transfers poorly to one- or two-GPU deployments. Measure one short run before sizing.
