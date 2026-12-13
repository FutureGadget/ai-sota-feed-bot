---
title: "Five to ten benign-looking examples in context can steer a model without tripping an LLM judge"
date: 2026-12-13
theme: injection-paths
evidence: [c6239b430fc739e7]
also: [agent-memory]
---
Steering by Osmosis builds short contexts of 5 to 10 request-response examples from general data, chosen greedily so that together they shift activations along a trait's persona vector.

- **Effect:** across four models and four traits (hallucination, evil, sycophancy, humor), the contexts beat random, semantic-retrieval and per-example baselines in 15 of 16 settings, by 25.5 points on average on a 0-100 scale.
- **Stealth:** the examples have low semantic similarity to the trait, and an LLM judge does not flag them as steering instructions.
- **Transfer:** they carry across model families and to models up to 235B parameters.

Few-shot stores, retrieved examples and shared memory are an injection path that reading the text will not catch. Control who can write to them.
