---
title: "Deleting a fact from agent memory fails while other records still let the agent re-derive it"
date: 2026-12-15
theme: memory-integrity
evidence: [6e7d966da7b7be4e]
---
Uproot treats forgetting as cutting every derivation route to a fact. It masks memory subsets, asks an adversarial LLM whether the fact is recoverable, isolates minimal routes, deletes the smallest set that blocks them all, and re-probes. It flags requests it cannot resolve.

- **Greedy deletion by retrieval rank** erased comparably but destroyed a protected record on nearly **one request in four**. Uproot destroyed one.
- **Native delete on two knowledge-graph backends** left the data in graph storage. Retrieval audits reported success while raw database queries still returned the fact.

Validate an erasure request by testing whether the fact can be reconstructed, at the storage layer too. A retrieval miss proves nothing.
