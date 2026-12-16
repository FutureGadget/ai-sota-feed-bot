---
title: "CertMem returns a remembered fact only when every consistent reading of the evidence agrees"
date: 2026-12-16
theme: recall-and-curation
evidence: [bd09d12f8be39954]
---
Agent memories assume every conflict has one winner: newest overwrites oldest, or the model picks. CertMem shows this breaks when evidence only partly orders the versions (a late-recorded fact, an unverified report, an undated statement) or when a fact depends on one that changed. The memory then answers confidently without support.

CertMem borrows certain answers from inconsistent-database theory. It stores extracted facts as versions under key constraints, dependency rules and deletions, orders them by source and valid time, and returns a value only if it holds in every preferred repair. Otherwise it says the answer is undetermined and why.

On three benchmarks, two harnesses and three models, the authors report far fewer wrong answers under dependency changes and deletions, and several times fewer tokens than full-context reading.
