---
title: "LangChain rewrote its Engine agent in under a month by scoring old and new builds on the same eval tasks"
date: 2026-12-15
theme: own-workload
evidence: [58926af85402ff21]
---
LangChain merged LangSmith Chat into Engine, a persistent agent, and moved it from TypeScript to Python, starting with one 50,000-line pull request. The team reports no negative user impact, and credits an eval suite built from its own traces.

- **Side-by-side runs:** the old and new versions answer the same tasks, so a regression appears as a lower score.
- **Tasks grade the diagnosis:** in one trace, an agent answered without reading its search results because they were silently replaced by a placeholder. Calling that a tool error fails, since every step succeeded.

The runtime moved to LangChain's Managed Agents: a sandbox per conversation, a subagent for long questions, thread summarization and scheduled jobs.

Build the side-by-side eval before a harness rewrite.
