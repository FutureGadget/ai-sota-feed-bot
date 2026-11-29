---
title: "Microsoft's CATES scores coding-agent config files for token waste without any model calls"
date: 2026-11-29
theme: harness-and-context
evidence: [32197a1223e00dc2]
also: [cost-controls]
---
Microsoft published CATES (Coding Agent Token Economics Standard) and a reference analyzer. It statically scans instruction files, prompt libraries, MCP configs, hooks, and editor settings against 49 stable rules: token efficiency, security, conflicts, and experimental **cache-shaping** checks such as volatile tokens in the always-loaded prefix. The default budget flags always-loaded config over **1,500 tokens**. A companion `cates-optimize` applies structurally checked trims.

The README is explicit about limits: savings are heuristic estimates, not measured spend, and a grade is not a safety certificate.

For builders: it is a cheap CI lint for config bloat that every session pays for. Measure real per-task cost separately before claiming savings.
