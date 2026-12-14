---
title: "Claude Enterprise Auto router picks model and effort from the first message, and is cost-neutral, not cheaper"
date: 2026-12-14
theme: vendor-spend-controls
evidence: [e9c6b6d4486520e1]
also: [agent-cost]
---
Anthropic shipped a beta model router for Claude Enterprise. Once an admin enables it, Auto reads the first message of each chat and picks Haiku 5.5, Sonnet 5.5 or Opus 5.5 plus an effort level.

- **Sticky by design:** the chat stays on the chosen model, because each model has its own prompt cache and a mid-chat switch reprocesses the conversation at full input price.
- **Cost (vendor-reported):** roughly neutral overall. Organizations that defaulted to Sonnet or Haiku tended to pay slightly more.
- **Policy interaction:** enabling Auto overrides per-model and effort limits for those three models.

Treat it as a way to aim frontier spend, not to cut it. Check the new Analytics page against your previous default before a wide rollout.
