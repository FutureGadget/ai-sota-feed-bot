---
title: "Fine-tuning an open model on a docs agent's own traces nearly matched a frontier model at 83% lower cost"
date: 2026-12-03
theme: cheaper-models
evidence: [53540c31dd948603]
also: [agent-evaluation]
---
LangChain fine-tuned GLM 5.3 Flash on tasks built from Chat LangChain's production traces and now runs it as the agent's main model. On 128 real user questions, scored 1 for correct, 0 for incomplete and -0.5 for confidently wrong, the fine-tune scores 0.735 against 0.679 for the base model. That is close to GPT-6.1 Sol at **83% lower cost** (vendor-reported).

For builders: a narrow agent's traces are a training set. With a scored eval that penalizes confident errors, an open model can take over a domain agent without a frontier bill.
