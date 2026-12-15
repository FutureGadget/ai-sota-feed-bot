---
title: "Just-in-time memory stores raw history at zero LLM cost and builds a memory only when a query hits it"
date: 2026-12-15
theme: local-first-stores
evidence: [8fed35615bdcd36a]
also: [agent-latency]
---
Eager memory construction spends several LLM calls on every write. On a device, each is a forward pass on the local NPU. This paper stores raw memory regions with no LLM call and constructs long-term memory only for regions a query touches, then keeps the result for reuse.

Construction also leaves the critical path. The answering call and the construction call share a prompt prefix, so construction reuses the KV cache that answering just produced and pays little prefill.

Across six datasets from three long-term memory benchmarks, the authors report lower construction cost and response latency with answer accuracy maintained. The abstract gives no figures.

The design fits any store where most written memories are never read.
