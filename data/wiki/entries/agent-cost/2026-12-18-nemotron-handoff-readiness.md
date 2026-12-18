---
title: "A fine-tuned 8B decision model times a one-way handoff to a cheaper model, cutting agent spend about 40%"
date: 2026-12-18
theme: routing
evidence: [2a314de7e8671607]
also: [agent-latency]
---
NVIDIA fine-tuned Nemotron 3.5 Decision to score, after every tool turn, whether a coding agent has resolved enough uncertainty for a smaller model to finish. Above a threshold, Switchyard sends the rest of the task, with full history, to the efficient model. The handoff is one-way.

- **Labels:** a larger teacher marked the earliest safe handoff turn in 1,727 trajectories; LoRA training used 52,260 balanced examples.
- **Results (vendor-reported):** actor API spend fell **44.2%** on Terminal-Bench 2.1 at a similar solve rate, and **39.0%** on DeepSWE 1.1 with a solve rate 2.95 points lower.
- At the highest threshold, the cheap model served 72.9% of requests for 15.4% of spend.

The READY score is a threshold to tune on your own workload, not a calibrated chance of success.
