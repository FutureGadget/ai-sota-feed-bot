---
title: "Across four coding harnesses, the cheapest one depends on the model, and run-to-run noise is two tasks in ten"
date: 2026-12-09
theme: harness-effects
evidence: [cd82e8f4f2b86107]
also: [agent-cost, agent-orchestration]
---
An independent run put six models through Claude Code, Codex, OpenCode V2 and Pi on ten DeepSWE tasks.

- **Vendor pairing:** Claude Code cost the least on Haiku 5.5 and Opus 5.5, and the most on all four non-Anthropic models, 1.36x to 2.85x the cheapest. Pi cost the least on three of those four.
- **Fixed overhead:** before any work, Claude Code and Codex send about 9K-12K tokens of system prompt and tool definitions, OpenCode about 5K, Pi 1.2K.
- **Noise:** with model, harness and tasks fixed, scores moved by up to 4 tasks between runs, 2.1 on average.

Ten tasks is a small sample and costs are list-price estimates. A one-task gap between harnesses is a tie; rerun on your own tasks before switching.
