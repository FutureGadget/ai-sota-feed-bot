---
title: "AgentGuard adds spend-per-minute caps and loop kills that per-call dollar limits miss"
date: 2026-12-01
theme: hard-caps
evidence: [f2dabf227b4dd906]
also: [agent-reliability]
---
AgentGuard is a zero-dependency open-source runtime guard. Beyond a per-action cap, it enforces `max_spend_per_minute`, which stops ten $2 calls in 60 seconds even though each is under the limit. It also kills consecutive tool loops, blocks duplicate retries after timeouts, allowlists tools, and gates irreversible actions on human approval.

For builders: per-call and per-run caps miss fast bleed. A velocity cap plus loop detection catches the failure while it is still cheap.
