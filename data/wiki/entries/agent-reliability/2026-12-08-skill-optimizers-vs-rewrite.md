---
title: "Agentic skill optimizers passed 53% of held-out tests; a single rewrite passed 83-93% and no skill 97%"
date: 2026-12-08
theme: verifying-the-work
evidence: [817f9eaad50d8d1d]
---
Skill optimizers refine the instructions and scripts a coding agent loads, using feedback from runs. This study compared three agentic optimizers with two simple rewriters and an agent with no skill, all on GPT-5.5, over 375 runs on four SkillsBench tasks. Each started from an empty skill or one with a wrong rule inserted.

- Rewriters' skills passed 93% and 83% of held-out tests; each agentic optimizer passed 53%.
- Optimizers removed the wrong rule in at most 50% of affected runs, against 95% for rewriters.
- With no skill the agent passed 97%.
- Teacher-guided search took 28.1 minutes per run against 11.1 for unguided.

Four tasks is a small base. The authors' order of operations: try no skill, then a simple rewrite, before agentic search.
