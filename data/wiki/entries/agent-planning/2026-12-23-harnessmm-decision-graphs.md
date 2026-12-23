---
title: "Executable decision graphs let a harness skip the model call after each tool result"
date: 2026-12-23
theme: loop-as-infrastructure
evidence: [93f5c5cb4d0c006c]
also: [agent-cost]
---
Microsoft Research's HarnessMinusMinus targets harnesses that invoke reasoning after every tool result, even when earlier calls already fixed the next actions. Its Executable Decision Graph binds resolved actions and literal arguments to causal dependencies and public execution guards, so later feedback decides when a node is ready without the model regenerating its content.

For builders: the per-step model call is a design choice, not a requirement. Decisions the model already made can be stored with guards and replayed. This is a technical report; check the savings on your own tool mix before trusting them.
