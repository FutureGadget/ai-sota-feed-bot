---
title: "GraphRAG returns text never ranked for relevance, so one document can carry an injection past retrieval"
date: 2026-12-10
theme: injection-paths
evidence: [6211c37a6b8e22a8]
also: [grounding, vector-kb]
---
**BadCarrier** (accepted at AAAI-27) exploits a structural gap in GraphRAG: the graph object that earns retrieval relevance is not the text shown to the model.

- **Attack:** one injected document holds a query-aligned *routing block* and a *prompt block*. Entities from the routing block gain graph access and propagate relevance; projection then returns the whole document, prompt included.
- **Result:** black-box, against Microsoft GraphRAG, HippoRAG 2 and PropRAG, it planted a harmless marker in 52.1-92.9% of GPT-4o-mini answers, 3.8-45.8 points above the strongest baseline, with about 79% fewer words than the graph-aware baseline.

For builders: a relevance threshold on graph nodes does not vet the source text they pull in. Filter or score the projected passages themselves before they reach the generator.
