---
title: "An MCP tool that returns the whole record leaks personal data into context, history and logs"
date: 2026-12-16
theme: auth-and-governance
evidence: [459f8900e00c36f4]
also: [tool-use]
---
An InfoQ runbook separates privacy from authorization for MCP servers. Authorization asks whether the agent may access the record. Privacy asks whether it needs all of it. A `get_customer` call for a shipping status that returns addresses, phone and support notes has no bug, only a default.

A returned field persists in up to four places:

- the model's context, where it shapes later generations;
- host conversation history;
- server debug logs and host telemetry;
- the next tool call, when the model copies fields into an email or ticket.

The server controls tool definitions, the query, the response shape and its own logs, and nothing downstream. The runbook's six stages ask, per field, the earliest point to drop it: schema, response, model boundary or log line.
