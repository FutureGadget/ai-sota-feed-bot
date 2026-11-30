---
title: "A proxy that archives turns instead of summarizing let a 32K local agent outlast a 128K window"
date: 2026-11-30
theme: local-first-stores
evidence: [ef546c630dcfa6ac]
also: [context-compaction]
---
Mnemonic Proxy sits between a coding agent (opencode) and a local model server and archives the original conversation text instead of summarizing it; the model fetches old turns with a `recall` tool. In the author's nine-turn test with Qwen3.5-9B on the same GPU memory, a plain 128K window filled near turn 6, while 32K plus the proxy reached turn 9 with turn-1 values intact.

The caveat is in the same report: the model used `recall` unprompted in one session of three. For builders: archive-and-recall frees context on small local GPUs, but recall still depends on the model deciding to look, so a hint or a forced lookup step is needed.
