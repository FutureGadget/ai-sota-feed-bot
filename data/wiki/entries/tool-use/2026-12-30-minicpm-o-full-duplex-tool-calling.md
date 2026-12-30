---
title: "MiniCPM-o 5.5 calls tools while it listens, but passes 42.8% of live actions"
date: 2026-12-30
theme: calling-reliability
evidence: [b40018d3d68954c0]
---
On vLLM-Omni's Realtime sessions, MiniCPM-o 5.5 makes two decisions for each second of input when tools are enabled: whether to speak and whether to call a tool. One call can span several input units, and the model keeps listening while the application runs it. A result can shape the next reply but cannot change speech already generated.

Vendor-reported (OpenBMB) on OmniLiveAct, 100 tasks over three runs: 42.8% Action Pass@1 and 37.0% Task Pass@1. A call passes only within ±2 seconds of the target event, with the exact tool name and an argument score of at least 4 of 5. The post names no baseline model.

For builders: time-aligned tool calls in voice agents still fail more often than they pass.
