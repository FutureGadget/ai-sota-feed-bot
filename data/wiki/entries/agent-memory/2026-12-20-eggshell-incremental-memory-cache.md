---
title: "Eggshell cuts repeated coding work with a hash-checked memory cache"
date: 2026-12-20
theme: local-first-stores
evidence: [c74c3680276a3ec5]
---
The open-source Eggshell prototype stores immutable source excerpts, tool outputs, file locations, and dependency hashes in a local database. Retrieval matching runs locally with Lean and CPU MiniLM, without online LLM calls; changed dependencies make prior work historical rather than reusable. Its self-run benchmark across 36 matched Codex pairs reports 70.1% lower total tokens while preserving all 114 required source originals. The project says that benchmark does not measure filesystem I/O or answer quality, so teams should check retrieval latency and task results on their own work.
