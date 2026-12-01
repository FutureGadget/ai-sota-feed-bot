---
title: "Scoring retrieved conversation turns jointly beats offline memory builders on LongMemEval with fewer tokens"
date: 2026-12-01
theme: recall-and-curation
evidence: [56889fb471ae6363]
---
Vernier selects evidence for long-term conversational memory in one pass: it scores the retrieved turns together, over a frozen retriever, rather than ranking each in isolation. The authors report gains on LongMemEval over offline memory builders and full-budget reranking while packing fewer tokens.

For builders: memory quality can improve at the packing step without building a memory index offline. Comparing candidates against each other catches redundant and complementary turns that independent scoring misses.
