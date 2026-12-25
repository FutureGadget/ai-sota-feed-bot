---
title: "Reasoning effort is becoming a trainable dial; Kimi's Toggle training cut tokens 25-30%"
date: 2026-07-18
theme: cheaper-models
evidence: [1e95bee9c26709cb]
---
Sebastian Raschka surveys how models learn low/medium/high reasoning modes: system-prompt conditioning, RL with per-token cost coefficients, SFT mixing thinking and non-thinking examples, or distilling several reasoning-depth specialists into one model.

Token use rises with the effort level, and a smaller model at higher effort can sometimes match a larger one at lower effort. Kimi's **Toggle** training method cut generated tokens by about **25-30%** with little change in benchmark scores (vendor report, measured on K2 Thinking). Tune model size and effort together, and effort becomes a per-request routing decision based on task complexity.
