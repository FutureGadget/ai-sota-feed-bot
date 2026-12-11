---
title: "Harness optimization got 84-89% of RL's gain on a 9B model for 15-27% of the cost"
date: 2026-12-11
theme: harness-choice
evidence: [e35d00e25fa1c761]
also: [agent-cost]
---
Beaker, which sells harness optimization, compared editing the harness (instructions, tools, code) with GRPO LoRA training on Qwen3.5-9B (vendor-reported, held-out test tasks):

- **AutomationBench:** the harness alone gained 89% as much as RL for 15% of the cost. It cut GPU cost per task 38% through fewer model calls (12.2 vs. 19.5), while RL raised it 30%.
- **AppWorld:** 84% of the gain for 27% of the cost.
- **Where RL led:** by 9-10 points on AppWorld's hardest level, and by 7.7 points on apps unseen in training.

Most of the AppWorld harness gain came from one instruction: submit no answer when a task asks only for an action.

For builders: fix the harness first; pay for training when the failures are in precise multi-condition execution.
