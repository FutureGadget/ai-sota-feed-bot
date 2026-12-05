---
title: "A lightweight span-level model localizes agent failures better than LLM trace readers on TRAIL"
date: 2026-12-04
theme: diagnosis
evidence: [ca1cdf63be0b7862]
also: [agent-observability]
---
On the GAIA split of the TRAIL benchmark, a small model that classifies each span of an execution trace scores 0.48 category F1 and 0.61 localization accuracy. LLM-based baselines that read the trace score 0.39 and 0.55. The span model also avoids the context-length limit that long traces hit.

Both results are low in absolute terms: about half of failure categories are still wrong.

For builders: a per-span classifier is a cheap first pass that can run on every trace, with an LLM reserved for the spans it flags. The results come from one benchmark and are author-reported.
