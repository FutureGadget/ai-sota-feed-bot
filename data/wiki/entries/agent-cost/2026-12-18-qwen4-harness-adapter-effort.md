---
title: "A LoRA harness adapter trained at every reasoning level cuts output tokens 21% per solved coding task"
date: 2026-12-18
theme: trimming-context
evidence: [69748ed582278ac1]
---
Hugging Face trained a single LoRA "harness adapter" for Qwen4-35B-A3B inside the Pi coding agent, with RL across the low, high and xhigh reasoning levels at once.

- **Why one level is not enough:** gains from training at one effort level did not transfer to the others. The chat template changes a system-prompt sentence per level, so a single-level adapter sees only one instruction.
- **Result (vendor-reported):** on SWE-bench Pro Hard, the adapter at `high` used **21% fewer output tokens per solved attempt** than the base model at `low`. Both reached 69.3% (avg@3) at `high`.
- The recipe uses TRL's AsyncGRPOTrainer; adapters are tagged `harness-adapter` on the Hub.

For self-hosted agents, a small adapter trained in your own harness is a cost lever that leaves base weights untouched.
