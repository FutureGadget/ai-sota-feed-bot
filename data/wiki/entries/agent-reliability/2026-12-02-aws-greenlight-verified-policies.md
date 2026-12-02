---
title: "AWS Greenlight compiles plain-English rules into proof-checked policies enforced on every agent action"
date: 2026-12-02
theme: deterministic-boundaries
evidence: [1d06c773ba9e680e]
also: [agent-sandboxing]
---
**Greenlight** has an LLM translate natural-language rules into **Dogwood** temporal-logic policies, converts them to Lean so automated reasoning can find loopholes between rules and tools, then compiles approved policies to SQL. Each action an agent attempts inside the deny-by-default **Strands Box** sandbox is checked against them, with an auditable proof per decision. AWS says a check adds **tens of milliseconds** per tool call. It ships as a plug-in for Claude Code, Codex, and Kiro and can replay past sessions against new policies.

The weak link is the translation: the proof covers the written spec, not whether the spec matches intent. For builders: review the generated policy itself, and replay history before you enforce it.
