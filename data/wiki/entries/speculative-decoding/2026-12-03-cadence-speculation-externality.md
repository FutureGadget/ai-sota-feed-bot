---
title: "Default speculative decoding slows a quarter of batched requests; Cadence caps each request's delay"
date: 2026-12-03
theme: serving-default
evidence: [2deaaaed6bfc48e9]
also: [agent-latency]
---
In a batch, every request waits through the same decode step, so one request's draft tokens lengthen the step for all. Only requests whose drafts are accepted are repaid. In one 112-request step, SGLang's default speculation raised throughput 13% over plain decoding while **26% of requests ran slower**.

Cadence is a per-step controller that caps each request's delay relative to autoregressive decoding. It always verifies one draft token per request when there is headroom, then fills the rest with the drafts expected to pay off most. On Qwen3-32B at 33.8 requests/s it raises throughput 1.30x over plain decoding and 1.26x over SGLang's default, cutting the regression rate from 31.4% to 0.53%.

For builders: mean throughput hides tail regressions. Check per-request latency before turning speculation on under load.
