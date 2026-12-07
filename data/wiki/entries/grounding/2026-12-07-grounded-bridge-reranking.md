---
title: "Rerankers demote the second-hop passage because it matches a bridge entity, not the query"
date: 2026-12-07
theme: better-retrievers
evidence: [f0fcd700d38e9f98]
also: [vector-kb]
---
In multi-hop QA the later-hop gold passage is relevant to an intermediate entity, not to the query text. Cross-encoders and listwise LLM rerankers score relevance to the query, so they demote or drop gold passages that retrieval already found. The authors confirm the cause with an oracle probe that injects the bridge.

Grounded-Bridge Reranking is training-free. One LLM call recovers the bridge entity through a citation-backed reasoning chain. A named-entity index with a global-frequency gate then grounds it against the corpus and promotes the hidden passage, with no graph and no second call.

Across four retrievers and six benchmarks (7,255 queries) it ranked first on recall@5 in every cell, by up to 15 points over no reranking, while decoding 3.5x fewer tokens than listwise reranking.
