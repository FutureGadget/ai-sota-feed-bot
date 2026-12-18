---
title: "Agent serving above all-miss throughput collapses into KV-cache thrashing; capping sessions prevents it"
date: 2026-12-18
theme: concurrent-serving
evidence: [bd8bd7bf4f54f383]
also: [agent-latency]
---
Multi-turn agents resend growing contexts and rely on prefix-cache hits. A preprint shows this has a hard stability limit: once load exceeds what the engine serves with every lookup missing, hits stop and queues grow.

- **Measured:** a one-minute surge of 200 sessions on SGLang or vLLM (FCFS) caused thrashing that lasted to the end of every initial run, raising median session latency **20.8-35.4x**.
- **Theory:** in an FCFS/LRU model the threshold equals all-miss capacity regardless of hit cost.
- **Fix:** bounding concurrent sessions kept hits in 30/30 runs. Load-aware routing across four replicas spread a surge to all four; per-replica caps did not.

Size admission control on cache-miss throughput, not on the hit-rate throughput you see in calm periods.
