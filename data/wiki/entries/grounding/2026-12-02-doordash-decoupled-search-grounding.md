---
title: "DoorDash splits web retrieval from reasoning behind a cached MCP gateway, cutting search cost 98%"
date: 2026-12-02
theme: retrieval-architecture
evidence: [4aae6a72107a23f7]
also: [agent-cost, mcp]
---
DoorDash's **Decoupled Search Grounding** is an MCP-compatible gateway between its query-understanding LLM and interchangeable search providers (Serper, Exa, Tavily, and native OpenAI/Anthropic search). Requests pass normalization, then exact and embedding-based semantic cache lookups; external search runs only on a miss, with provider fallback on failure.

Reported numbers:
- Accuracy matched native grounding: **93.90% vs 93.40%** on 7,988 retail queries.
- Search cost per 1,000 queries fell from **$7.90 to $0.11** (model inference excluded).
- Retrieval depth 2 to 6 raised SimpleQA from 78.7% to 84.9%; gains flattened after six.

Native search still won on the freshness benchmark. For builders: own the retrieval layer so providers and caches are swappable, but keep a fresh path for time-sensitive queries.
