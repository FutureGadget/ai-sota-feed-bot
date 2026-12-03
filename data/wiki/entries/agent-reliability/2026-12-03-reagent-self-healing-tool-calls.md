---
title: "ReAgent's closed loop cuts hallucinated tool calls from 95% to 10% of an open model's conversations"
date: 2026-12-03
theme: hallucination-containment
evidence: [2ed31d60f5e705f7]
also: [tool-use]
---
Untuned Aya Expanse 32B solves 14.5% of τ²-bench customer-service tasks, and 95% of its conversations call an unavailable tool, fabricate an argument, or repeat a failed call. ReAgent localizes those failures with a rule-based classifier, takes benchmark-verified corrections from an open-weight teacher, retrains with QLoRA, and lets a preregistered gate decide deployment.

Hallucinated conversations fall to 10% and success rises to 51.5%, then 60.0% with longer training, comparable to GPT-4.1 (61.5%) at under a third of the cost. Unconsented state changes drop from 0.152 to 0.010 per conversation. The gate rejected one adapter that hallucinated less but solved nothing more.

For builders: structural tool errors are fixable with a verified-data loop. Decision errors remain, so gate deployment on task success.
