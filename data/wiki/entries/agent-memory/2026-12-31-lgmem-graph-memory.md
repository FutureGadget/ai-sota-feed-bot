---
title: "LGMem builds a memory graph without LLM calls and cuts memory token use 97.95%"
date: 2026-12-31
theme: architectures
evidence: [a62b382f0479f4b2]
---
LGMem builds its memory graph from raw dialogue with lightweight entity and keyword extraction, no LLM calls, then retrieves iteratively with reflection guidance. Authors-reported results: on LongMemEval-S, QA accuracy is 2.5% higher than the strongest baseline (with GPT-5.6-Luna) while generative token use for memory construction and access drops 97.95%. On BEAM (histories of 100K to 1M tokens), relative QA score rises 8.4%-13.3% and token use falls 28.2%-84.5%.

The abstract does not name the baselines. For builders: memory writes need not cost a model call per turn; check the baselines on your own workload before adopting.
