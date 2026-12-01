---
title: "Hidden-state probes withhold 52% of inappropriate tool calls on BFCL at a 5% false-positive rate"
date: 2026-12-01
theme: guarding-the-call
evidence: [6c08f44d832359ed]
---
T-Lens is a training-free method that reads a model's hidden state for two signals, uncertainty and whether a tool applies, and withholds the call when they fail. On BFCL it stops **52%** of inappropriate calls at a **5%** false-positive rate and says which signal triggered.

For builders: this is a pre-call guard that needs open weights, since it reads activations. It complements schema and policy checks, which see only the call's arguments, not whether the model should have called at all.
