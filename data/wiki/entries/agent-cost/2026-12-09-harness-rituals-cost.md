---
title: "Verification rituals written for older models now add 23-89% cost with no accuracy gain"
date: 2026-12-09
theme: harness-and-context
evidence: [f00e832cfc9d9741, 57aa298e91cfb8aa]
also: [agent-orchestration, model-drift]
---
Anthropic lists harness structure that patched older models and now only costs tokens (vendor-reported, toy support-desk benchmark on Claude Opus 5.5):

- **Re-check instructions:** telling the model to look an order up again after any refund or escalation raised cost about 23%, no accuracy gain.
- **Per-call reviewers:** a reviewer agent checking every tool call raised cost per ticket about 89%, no accuracy gain. Move the check to one completion check at the end.
- **Think tools and "reason out loud" prompts:** redundant with interleaved thinking.
- **Fixed rules:** Claude Code removed over 80% of its system prompt with no measurable loss on coding evals.

Re-audit harness instructions at each model upgrade; the post ships `harness-audit` and `prompt-audit` commands for it.
