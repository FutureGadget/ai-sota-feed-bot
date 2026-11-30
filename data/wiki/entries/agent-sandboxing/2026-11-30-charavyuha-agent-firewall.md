---
title: "An open-source agent firewall enforces access and action policy outside the prompt, Linux-only for isolation"
date: 2026-11-30
theme: permission-policy
evidence: [5c83aa70df6d6480]
---
Charavyuha is an open-source runtime that sits between an agent and its resources: it controls what the agent can access, which actions it can take, and how it recovers on failure. Protected credentials and MCP isolation rely on bubblewrap and unprivileged user namespaces on non-root Linux.

The limits are stated plainly: Windows and macOS get no equivalent isolation boundary, and developers must configure permissions and route protected operations through the enforcement point themselves. For builders: policy only binds the calls you route through it, so audit which tools bypass it.
