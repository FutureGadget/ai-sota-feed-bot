---
title: "Anthropic field engineers: 14 of 15 agent deployments stalled on backend access and eval data, not the agent"
date: 2026-12-14
theme: production-runtimes
evidence: [253cb125cc36537c]
also: [agent-evaluation, mcp]
---
Anthropic asked 15 forward deployed engineers about recent enterprise builds. In 14, the infrastructure the agent needed was missing at kickoff. Data access took about five months on one project, and production MCP servers about two on another.

Their checklist for a custom build:

- **Backend capacity:** internal systems are rate limited for humans clicking. Estimate peak agent load and load-test first.
- **One gateway:** a single authenticated MCP endpoint with a credential per environment, so evals and production share a route and every call is logged.
- **Frozen copy:** closed cases from a time-stamped replica become test cases, with resolutions hidden.
- **Shared runtime:** 100 cases at five trials is 500 runs, too many for a laptop.

Request these from system owners before writing the agent.
