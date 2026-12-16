---
title: "NVIDIA's open 8B decision model answers bounded agent choices in about 18 ms without generating text"
date: 2026-12-16
theme: less-work-per-step
evidence: [aaad0062b6c5af23]
also: [agent-cost]
---
NVIDIA released Nemotron 3.5 Decision, an open 8B model for the short-list choices inside an agent step: which tool, is this action safe, is this passage relevant, escalate or not. It returns a probability per option and writes no text.

- **Latency (vendor-reported):** median about 18 ms per decision on one RTX PRO 6000.
- **Two modes:** fast mode reads the state once and answers every question in one pass; accurate mode reads the state with each question, which helps on long inputs.
- **Probabilities** let the application send low-confidence calls to a larger model or a person.
- **Open weights** can be post-trained on your own labels and thresholds.

NVIDIA cites decision models at over 20% of OpenRouter requests from mid-September to late October 2026.
