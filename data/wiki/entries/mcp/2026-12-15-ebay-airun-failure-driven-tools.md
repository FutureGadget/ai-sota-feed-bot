---
title: "eBay raised its MCP server's agent success from 60% to 85% by fixing tool descriptions from logged failures"
date: 2026-12-15
theme: servers-in-production
evidence: [f1b4dd15b2fb2566]
also: [tool-use]
---
AIRun exposes observability data for eBay's messaging infrastructure over MCP to an incident-investigation agent. Six months of production surfaced failures a human-facing API hides: agents omitted critical query constraints, misread ambiguous schema descriptions, and failed silently on timeouts.

The team's loop is instrument, observe, diagnose, remediate, verify. It logged tool use, catalogued 89 failures by root cause, added anti-pattern examples to tool descriptions, made long queries asynchronous, and trimmed token overhead as the suite grew.

- **Execution success:** 60% to **85%** across 1,200+ agent queries.
- **Partition-filter omission:** 75% to **5%**.
- A December gateway snapshot shows 93.6% call success over 1,446 calls.

Log every agent tool call from day one. The failure catalogue is the backlog for your tool descriptions.
