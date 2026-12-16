---
title: "AgentMerge folds fine-grained roles into composite ones and cuts multi-agent tokens about in half"
date: 2026-12-16
theme: topology-and-roles
evidence: [83c47276fa6cf818]
also: [agent-cost]
---
Multi-agent optimizers add or prune nodes and edges but treat each role as atomic. AgentMerge merges several roles into one composite role instead.

- **Offline:** it learns which roles to merge, independent of topology.
- **Runtime:** it also merges agent nodes whose outputs are similar, with no further training.
- **Result:** across six benchmarks with a DeepSeek-V3 backbone, higher average accuracy than post-pruning baselines while using **47.1% to 56.1% fewer tokens**.

Overly fine roles cost tokens out of proportion to the accuracy they add. Before pruning agents from a pipeline, test whether two roles can share one prompt.
