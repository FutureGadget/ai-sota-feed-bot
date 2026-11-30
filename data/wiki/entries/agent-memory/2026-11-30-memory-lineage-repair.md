---
title: "Provenance graphs find 95-100% of stale conclusions in agent memory, but finding them is not repairing them"
date: 2026-11-30
theme: memory-integrity
evidence: [1da85df485389820]
---
When a fact in persistent agent memory changes, conclusions derived from it go stale. This arXiv paper tests LLM-attributed provenance graphs (each memory records what it was derived from) in a controlled testbed: following the lineage reaches **95-100%** of the stale descendants.

The second finding matters more: repair adequacy differs from structural fidelity. A correct lineage graph tells you which memories to revisit; it does not make the rewritten memory correct. For builders: store derivation links on every written memory so invalidation is a graph walk, and evaluate the repair step separately from the lookup.
