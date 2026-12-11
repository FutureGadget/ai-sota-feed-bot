---
title: "Poisoned documents at a 9.6% ratio reached top-k on every query and flipped 91.5% of answers, black-box"
date: 2026-12-11
theme: adversarial-evidence
evidence: [37612e22dd576a6a]
also: [vector-kb]
---
**DP-RAG** runs parallel clean and poisoned vector stores, so the effect of document poisoning is isolated with no access to weights or pipeline code. It delivers three attack types as publication-style documents: keyword stuffing to anchor retrieval, context-window bloating, and Unicode manipulation to evade parsing.

Over 400 query executions on an academic corpus with 9.6% poisoned documents (author-reported):

- **Retrieval:** 100% top-k penetration, average poison rank 1.4.
- **Generation:** 91.5% mean attack success, and 90% on a second model family.

For builders: all three attacks enter at ingestion, so that is where to screen. A parallel clean index is a way to measure your own exposure.
