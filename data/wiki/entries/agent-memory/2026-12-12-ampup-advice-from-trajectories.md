---
title: "AmpUp Memory learns per-task advice from successful runs and reports +19 to +29 points on agent benchmarks"
date: 2026-12-12
theme: recall-and-curation
evidence: [66473e91b7081a39]
---
AmpUp Memory (Apache-2.0, Rust) treats memory as learned procedure, not recalled facts. Before a task the agent calls `get_advice` and gets one skill for that kind of task. The skill is learned from judged or rewarded past runs, or compiled from your docs before there is any run history. Facts carry their source and its read permissions. Everything is stored as Apache Iceberg tables in a catalog you run.

Vendor-reported, on Claude Haiku 5.5:

- **ORCA-bench:** root-cause accuracy 6.3% to 35.2%, at 26% lower cost per task.
- **CRMArena-Pro:** 57.6% to 76.7%.
- **tau2-bench banking:** +3.1 points, within noise.

The README says Mem0 scores higher on LoCoMo and LongMemEval: pick by whether you need recall or improvement across runs.
