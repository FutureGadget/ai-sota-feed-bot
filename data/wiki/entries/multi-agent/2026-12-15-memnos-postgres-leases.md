---
title: "Memnos coordinates Claude Code, Codex and Gemini CLI with Postgres leases and no orchestrator process"
date: 2026-12-15
theme: parallel-coding-agents
evidence: [3ba3f635fbb30141]
---
Memnos (v0.2.8) lets separately run coding agents coordinate through the Postgres that holds their memory, with no framework owning them.

- **Handles:** each session registers a namespaced name with harness, machine ID and PID, and heartbeats. PID liveness checks are guarded by machine ID.
- **Leases:** a unique partial index on `(namespace, key) WHERE released_at IS NULL`. Acquire is an `INSERT ... ON CONFLICT DO UPDATE` that succeeds only if the lease expired or the holder is renewing. Postgres arbitrates.
- **Handoffs:** direct messages pair with structured `handoff` memory records (branch, decisions, blockers).

The authors state the limit: leases are advisory, and nothing stops an agent from editing a file it holds no lease for. Enforce the check with hooks.
