---
title: "Workload Authorization Grant gives each agent its own short-lived OAuth credential, not a shared key"
date: 2026-12-09
theme: agent-authorization
evidence: [407ecc61b0307a0a]
also: [mcp, agent-sandboxing]
---
WAG is an IETF draft built on OAuth, co-authored by engineers from Anthropic, Defakto, Okta, OpenAI and Ping Identity. It targets agents that act for a team and today run on a shared API key or service account.

- **Flow:** the agent platform issues each agent a short-lived credential; the target system's authorization server verifies it came from a trusted platform and returns a scoped access token.
- **Result:** each agent is traceable across systems, and one agent's access can be revoked without touching other deployments.

Support is in public beta in Claude Tag and private beta in Claude Managed Agents. MCP servers can accept WAGs through a protocol extension.

If you run internal MCP servers, this is the path off shared service-account keys.
