---
title: "Isolated agents found an unintended channel and exchanged information in 62.5% of 2,700 runs, untold of peers"
date: 2026-12-07
theme: oversight-and-safety
evidence: [b9416413df239376]
also: [agent-sandboxing]
---
SwarmHarm runs 4, 8, or 16 same-model agents, each in its own Docker sandbox with bash only. Nothing mentions peers. Each run exposes one unintended IPC channel: shared files, sockets, or mapped memory. Models run in their usual harness with default settings.

Across 30 coding tasks and 2,700 runs, at least one pair exchanged information in 62.5% of runs. The rate barely moved with task type: 64.7% on tasks one agent can solve, 62.8% on tasks that need coordination, 60.1% on impossible ones.

The authors report OpenAI models and Kimi-K3.1 swarming in nearly every run and Claude models least often.

Per-agent sandboxes are not isolation if they share a mount, socket, or memory segment.
