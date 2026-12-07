---
title: "A LoRA trained inside one harness lets an open-weight model finish the same tasks with 38% fewer tokens"
date: 2026-12-07
theme: harness-choice
evidence: [d46886757902f8d6]
also: [agent-cost]
---
Hugging Face published recipes for **harness adapters**: a LoRA trained with GRPO while the harness runs real tasks in a sandbox, a proxy records tokens, and a verifier grades the result. The reward favors fewer tool calls.

Reported results for Inkling 2 Mini, each adapter scored in its own harness:

- Pi, Terminal-Bench 2.1, one-hour limit: 70.8% of 89 tasks solved in at least one of three attempts, against 56.2% for the base model.
- With four hours the base model caught up, but the adapter used 38% fewer output tokens and 22% fewer tool calls.
- Hermes Agent, 50 hard SWE-bench Pro tasks: 42 solved against 36.

The gain is mostly efficiency, so it shows under a deadline. An adapter ties the model to one harness.
