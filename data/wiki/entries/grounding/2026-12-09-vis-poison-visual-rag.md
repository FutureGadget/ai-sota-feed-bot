---
title: "Poisoned images alone flip multimodal RAG answers over half the time; screening cuts that to a third"
date: 2026-12-09
theme: adversarial-evidence
evidence: [226255daaeb38f81]
also: [prompt-injection]
---
Vis-Poison attacks multimodal RAG with images that misrepresent a fact, with no manipulated caption or embedded text for a text filter to catch.

- On two 30K-entry knowledge bases, black-box end-to-end attack success is 53.2-59.7%, and 76.6% gray-box.
- Given a poisoned image, all five generators gave the attacker's answer on over 60% of questions they answered correctly without retrieval.

Detection is weak by default: across six multimodal models, visual-factuality F1 averages 27.1%, rising to 47.6% when the checker is given the entity name and the question. Screening retrieved images that way cut average attack success from 56.0% to 33.3%.

A third of attacks still land, so image corpora need provenance controls at ingestion.
