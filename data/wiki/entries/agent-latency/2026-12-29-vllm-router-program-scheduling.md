---
title: "vLLM-Router schedules whole agent programs, cutting mean time-to-first-token 5.58 s at a 95% cache hit rate"
date: 2026-12-29
theme: agent-traffic
evidence: [6432631544f09168]
---
The vLLM team reports that a 95% prefix-cache hit rate did not stop requests from queueing: under session-based consistent hashing (vLLM-Router 0.1.15), requests averaged 19.58 s in the engine queue. Their experimental router admits work per multi-turn program and weighs prefix reuse against live replica load.

Vendor-reported, replaying AgentX Full (98,827 requests) on 16 H20-3e GPUs at 128 sessions: mean time-to-first-token fell from 21.23 s to 15.65 s, while end-to-end latency moved 1.71% and throughput 0.14%. The cache hit rate stayed about 95%.

For builders: with sticky sessions, check queue time, not just hit rate. The gain is first-token latency, not throughput.
