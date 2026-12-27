---
title: "Netflix serves 300+ models on one platform by treating a model as a workflow"
date: 2026-12-27
theme: beyond-the-engine
evidence: [371064e1a9f2a65e]
---
Netflix's AI Platform team (QCon AI New York 2026) reports that its consolidated inference platform serves about one million requests per second across more than 300 models, at p95 latencies from about 10 ms to 1.5 seconds.

The design choice: "a model is a workflow, not a set of weights." The workflow fetches data, computes features, runs inference and post-processes, and user code ships with it.

In one CPU recommendation benchmark, in-process JNI inference sustained 89 requests per second at 120 offered (p99 7,850 ms, 1.7% errors). A co-located container handled 119 (p99 1,130 ms, no errors). The speakers call it one workload, not a ranking. Self-hosting stops at one eight-GPU node, about 300B parameters.

For builders: latency budgets live in the whole workflow, not the engine.
