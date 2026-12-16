---
title: "MiniMax's MSA2 stores one vector as both key and value and reports a KV cache one quarter the size"
date: 2026-12-16
theme: kv-state
evidence: [ca8d7835c0fac672]
---
MiniMax published Sparse Attention 2 (MSA2), reported by SDxCentral. A single vector serves as both key and value, and query heads read one shared compact cache per layer. All figures are MiniMax's.

- **KV size:** one quarter of its previous design.
- **Block selection two layers early:** the model picks which context blocks it needs two layers before it reads them. That head start lets its MFlashKV engine fetch them from SSD, easing pressure on high-bandwidth memory.
- **Long prompts:** 4.48x faster, against 3.26x for DeepSeek V4-Pro's Compressed Sparse Attention.

MiniMax uses MSA2 in every attention layer of its M4 model. KV size is becoming an architecture choice made at training time, so memory per session depends on the model family as much as on the engine.
