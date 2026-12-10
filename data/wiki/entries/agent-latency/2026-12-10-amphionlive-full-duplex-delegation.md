---
title: "AmphionLive pairs an always-on speech frontend with an async backend agent, deciding turns every 80 ms"
date: 2026-12-10
theme: beyond-the-engine
evidence: [f05233fd116c8057]
---
**AmphionLive** is an open-source full-duplex voice agent: data, models and a harness that plugs into Claude Code, Codex CLI, Pi and DeepSeek Harness.

- **Split:** a small Thinker-Talker frontend (1.7B, 4B or 9B, LoRA-adapted from public LLMs) handles conversation and makes turn-taking and barge-in decisions every 80 ms. A backend LLM agent runs tool calls asynchronously.
- **Effect:** the user hears progress, interrupts, or steers a running task while speaking, tool calling and listening run concurrently.
- **Data:** EmiliaDuplex, 55.8k generated hours of two-channel dialogue with asynchronous delegation.

The authors report that the 9B model leads evaluated open full-duplex models on tool use. For builders: voice agents hide tool latency by decoupling the talking loop from the working loop, the same overlap pattern coding harnesses use.
