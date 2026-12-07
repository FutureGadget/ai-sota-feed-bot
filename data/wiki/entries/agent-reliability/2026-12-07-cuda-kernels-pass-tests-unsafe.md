---
title: "One in seventeen test-passing LLM-written CUDA kernels has a memory or thread-safety violation"
date: 2026-12-07
theme: verifying-the-work
evidence: [9335e3bdcdaaaf58]
also: [agent-benchmarks]
---
A study across eight models, two public benchmarks, a production agentic framework, and agentic optimization loops checked GPU kernels that had already passed their tests. About one in seventeen reads out of bounds, reads uninitialized memory, or has a data race. Nearly half of those return correct outputs while violating.

Half the violations occur at untested inputs, so a sanitizer run on the tested inputs misses them too.

The fix that worked was checking safety in every round of the optimization loop. It cut GPT-6 Sol's unsafe final kernels from 17 to 2 of 157, at a 14% speed cost for the simplest check.

Kernel leaderboards and optimization loops that accept on tests alone are accepting these kernels.
