---
title: "SpannerCG replaces repeated code scans with graph queries"
date: 2026-12-20
theme: harness-and-context
evidence: [54c0130a11713aee]
also: [tool-use]
---
Google released Spanner code graph (SpannerCG), an open-source indexer and MCP tool that maps syntax, symbols, call paths, and cross-repository dependencies into graph metadata in a private Spanner instance. Agents can query code slices, callers, and impact paths instead of repeatedly scanning files. Google's internal A/B tests on open-source multi-file repositories report up to 50% fewer tokens and 65% fewer tool calls, with savings varying by repository and harness. Precomputed code relationships can lower the cost of repository exploration, but teams need to measure their own indexing and query costs.
