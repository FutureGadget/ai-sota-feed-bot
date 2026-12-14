---
title: "TOAST compiles the user request into a checked requirement, so no model reads untrusted text to approve a call"
date: 2026-12-14
theme: harness-controls
evidence: [1801a84dd9ab2880]
---
TOAST turns the user request into a security requirement in a small DSL before any tool output is read. Trust then follows who can write the data: only parts of a tool output that the tool spec marks trusted may refine the requirement. A harness checks every state-changing call against it and returns violations as feedback.

On AgentDyn with four agent models (paper-reported):

- **Security:** attack success fell from 21.1-44.6% to at most 3.6%.
- **Utility:** at least 86% of the undefended agent's utility under attack, up to 43.5 points above the strongest system-level defense, at comparable runtime cost.

Fixed plans block data-dependent tasks; this lets the plan change without letting attacker text vote. It depends on tool specs that state who writes each field.
