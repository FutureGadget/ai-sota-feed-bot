---
title: "Agents that replace a tuned retriever fail at search; calling it as a tool lifts multi-evidence answers"
date: 2026-12-08
theme: recall-and-curation
evidence: [db591836cb757384]
also: [grounding]
---
On ATM-Bench, which asks questions whose evidence is scattered across years of a user's photos, videos, and emails, memory systems score below 20 on multi-evidence questions. The authors find two separate limits: LLM agents that replace a hybrid, query-adaptive retriever fail at search itself, and even oracle retrieval leaves most multi-evidence questions unanswered.

REMMI keeps both. The agent organizes relevant memory into events at question time and calls the tuned retriever as a tool beside its own search. Multi-evidence quality rose from 32.8 to 49.8 with about 30% fewer tokens per quality point. The hard split has 31 questions, so treat the size of the gain as provisional.

The placement rule: pipelines find single pieces of evidence, agents compose many.
