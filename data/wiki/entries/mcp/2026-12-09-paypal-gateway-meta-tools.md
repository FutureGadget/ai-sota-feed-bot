---
title: "PayPal fronts ~200 MCP servers with one gateway that re-checks authorization at execution"
date: 2026-12-09
theme: servers-in-production
evidence: [b0ea40f23bba2fd2]
also: [tool-use, prompt-injection]
---
PayPal's enterprise MCP gateway connects nearly 200 servers and 3,318 tools and has handled 3.6M tool calls (PayPal-reported, via InfoQ).

- **Identity:** clients authenticate once; the gateway carries the caller's identity through discovery and execution, and checks access at both server and tool level.
- **Re-check:** authorization is validated at discovery and again before execution, not only at connect time.
- **Context:** instead of thousands of schemas, the model sees two meta-tools, `tool_search` (semantic search over tools the caller may use) and `execute_tool`.
- **Onboarding:** registration scans sources and dependencies and inspects tool metadata for misleading descriptions or hidden content.

The team's summary: forwarding requests was the easy part; identity, authorization and onboarding took most of the time.
