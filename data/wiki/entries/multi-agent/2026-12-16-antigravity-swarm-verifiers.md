---
title: "Google Antigravity's /swarm splits a task across worktree-isolated agents with verifiers before merge"
date: 2026-12-16
theme: parallel-coding-agents
evidence: [cf1abe59358fab83]
---
Google made `/swarm` and Orchestrator available to Google Cloud customers in Antigravity, alongside Gemini 4 Neon.

- **Coordinator:** the main thread triages slices of work to subagents, each in its own context window and Git worktree, so concurrent edits and builds do not collide.
- **Verifiers:** independent agents inspect diffs and run tests before a merge.
- **Idle agents** sleep on a shared message board; a Board and Graph view tracks the run.

Google's stated reason is context pollution: logs and dead ends from one long thread crowd out what matters. Docusign reports (customer quote, no figures) upgrading a shared library across dozens of services this way.

The pattern fits independent slices with their own tests. The post gives no token cost.
