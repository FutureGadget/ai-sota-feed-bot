---
title: "An MCP front door that shows five lookup tools instead of 184 cuts upfront tool tokens from ~54K to ~800"
date: 2026-12-02
theme: discovery-and-definitions
evidence: [a2c9a9ada259f76c]
also: [mcp, prompt-injection]
---
**switchboard**, a one-person open-source project, sits in front of an MCP gateway and exposes `search`, `describe`, `read`, `write`, and `more`. `search` ranks the route's tools with BM25. In the author's setup, **184 tool definitions cost about 53,908 tokens** before any call; behind switchboard the upfront cost was **about 779** (a chars/4 estimate).

Writes are decided by config, not by the tool's own description: unlisted servers default to write, and `destructiveHint` forces it. Each write goes to a human on Telegram with every argument shown, runs once with exactly those arguments, and fails closed on deny, timeout, or outage.

For builders: lazy tool lookup removes the definition tax, and read/write classification belongs to the operator.
