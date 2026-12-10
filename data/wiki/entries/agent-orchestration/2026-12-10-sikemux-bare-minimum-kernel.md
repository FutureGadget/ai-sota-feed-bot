---
title: "Sikemux swapped cognitive scaffolding for a deterministic kernel; gateway tool overhead fell to 1,164 tokens"
date: 2026-12-10
theme: harness-choice
evidence: [92195b5b104c61f7]
also: [mcp, agent-memory]
---
Sikemux audited its multi-agent framework and removed code that out-thinks the model: cue-word memory rules, background LLM summarizers, compiled orchestrator prompts and 70 upfront MCP tools. What remains is a Rust kernel of worktrees, shared state and verifiers. Figures are self-reported.

- **Tool surface:** 70 direct tools became 26, then a gateway exposing `guide`, `call` and an index at 1,164 turn-1 tokens.
- **Trap:** marking multiplexed tool families always-load grew the eager tier 3.38x (979 to 3,306 tokens), because every sub-action schema rides along.
- **Prompt:** 1,009 tokens to 152, with skills loaded on demand.
- **Memory upkeep:** LLM summarizers replaced by a deterministic linter under 10 ms.

For builders: put isolation, state and credentials in code; leave planning and notes in plain files that models can outgrow.
