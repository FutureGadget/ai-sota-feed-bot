---
title: "On narrow tasks, LoRA fine-tuning of sub-4B models overtakes in-context examples at about 50 labels"
date: 2026-12-04
theme: cheaper-models
evidence: [968a5cc2b05b43e5]
---
The study compares three in-context selection strategies, LoRA with per-task tuning, and the GEPA prompt optimizer on 17 narrow tasks with Qwen3 at 0.6B, 1.7B, and 4B, using up to 200 labeled samples.

In-context gains saturate by 25-50 examples. Fine-tuning keeps improving and overtakes every in-context strategy at about 50 labels on average, earlier on the two smaller models. Task category can reverse the order. GEPA was not competitive in this setup.

The cost analysis finds that, with merged adapters serving one task, the amount of labeled data decides the cheapest method more than request volume does.

For builders: for a classifier- or extractor-style step, collect 50-200 labels before paying for long few-shot prompts on every call.
