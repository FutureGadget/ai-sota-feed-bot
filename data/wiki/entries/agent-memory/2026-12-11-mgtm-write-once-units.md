---
title: "Writing memory once per adjacent chunk matches complex stores at under a quarter of the write tokens"
date: 2026-12-11
theme: architectures
evidence: [43f0c76443c7bf4d]
also: [agent-cost]
---
Memory systems that extract atomic facts turn by turn re-send the surrounding dialogue on every write, then scatter facts from one event across the store. **Multi-Granular Tree Memory** splits the interaction stream into disjoint adjacent units and processes each once, producing a parent summary and its child facts. At query time a summary hit pulls in all its children; dense and BM25 retrieval add evidence from other units.

Across three benchmarks covering text and visual memory, it posts leading LLM-judge scores with at most 22.3% of the write-stage generative tokens of comparably accurate baselines (author-reported).

For builders: measure write cost separately from recall, and try a two-level layout before a graph.
