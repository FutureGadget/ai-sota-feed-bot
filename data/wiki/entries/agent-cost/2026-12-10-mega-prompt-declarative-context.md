---
title: "Assembling known context up front cuts transmitted tokens 3-15x on documentation, but not on code changes"
date: 2026-12-10
theme: harness-and-context
evidence: [8ead47076cc5f446]
also: [context-compaction]
---
Coding agents discover context by tool calls, and every result is re-sent on the next request. **Mega-Prompt** instead assembles task context from a declarative JSON config into an inspectable bundle, sent as one request or used to seed an agent loop.

Tested against OpenCode and pi with four LLMs on nine repositories:

- **Documentation, single request:** about 3-15x fewer transmitted tokens, with documents accepted in at least eight of nine runs.
- **Features and bug fixes, seeded loop:** matched the agents, with the fewest requests on three of four LLMs. Where the endpoint cached input, freshly processed tokens were about equal.

For builders: when the relevant files are known in advance, skip the discovery loop. Keep the loop for tasks that must apply and test a change.
