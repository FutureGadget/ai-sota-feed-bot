---
title: "A 3.5 MB learned policy edits the workflow graph per query, with no LLM calls during the search"
date: 2026-12-08
theme: topology-and-roles
evidence: [c879e52b03d9628b]
also: [agent-orchestration]
---
MorphFlow adapts a multi-agent workflow's topology to each query. It starts from a population of graphs that performed well offline and applies a few typed edit operations, with a validity screen that keeps every candidate an executable DAG. Execution signals pick the final workflow.

The editor is a masked Dueling-DQN policy of 3.48 MB trained offline from execution feedback. It makes no LLM calls while searching and transferred across execution backbones without retraining.

The paper reports 80.64% average performance across five benchmarks, ahead of the compared workflow-search baselines, while staying on the accuracy-cost frontier. These are author-reported.

The design choice worth copying is editing known-good graphs under a validity check, not generating workflows from scratch.
