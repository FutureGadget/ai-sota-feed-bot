---
title: "A purpose-built on-call agent matches frontier models on ORCA-bench root causes at about 25x lower cost"
date: 2026-12-02
theme: agentic-rca
evidence: [e256b7113d83ea0b]
also: [agent-benchmarks, agent-cost]
---
Polylane ran its on-call agent and frontier models in general harnesses (Claude Code, Codex, OpenCode) on the public **ORCA-bench** set: 755 replayed incidents in the OpenTelemetry demo, including 138 quiet periods where the right answer is "nothing broke". Vendor-reported results:

- Polylane: **80.0%** accuracy, **$0.14** per task.
- Gemini 4 Neon: 78.4%, $3.50. Opus 5.5: 76.7%, $2.00.
- From easy to hard incidents, general agents dropped 12-43 points; Polylane dropped about 7.

It credits a service topology graph, one-call tools such as `getBlastRadius`, and memory that cut tool calls per task from 37 to 25.

For builders: the gap is cost and hard-case robustness, not headline accuracy. Domain tools and a topology map buy both.
