---
title: "Prefill is inelastic and decode is elastic, so a burst of long agent prompts blows up TTFT first"
date: 2026-12-07
theme: agent-traffic
evidence: [8ed318671eb657f1]
also: [scalability]
---
An engineer's explainer on inference routing gives a model for capacity planning. The post reports no benchmarks.

- **Decode is elastic.** Continuous batching lets batch size settle along an interactivity-throughput curve. A burst slows every request a little.
- **Prefill is inelastic.** It already processes large chunks (8,192 tokens or more at a time) and caps at a fixed token throughput. A burst queues requests and time to first token explodes.

Coding-agent traffic averages about 128K tokens of context per request, so prefill is the binding limit. Prefill/decode disaggregation lets each phase be sized separately.

The post models a well-tuned engine as a black box with measured curves, then scales with replicas and routing.
