---
title: "Preflight scans agent skills, plugins, and hooks for secrets, hidden Unicode, and auto-run code before install"
date: 2026-11-29
theme: guardrails-and-verification
evidence: [ac95856970d5301b]
also: [prompt-injection]
---
Preflight is a local CLI that inventories everything a coding agent loads (skills, plugins, hooks, settings, with token cost) and scans each item for secrets, injection text, invisible Unicode, auto-running hooks, and settings that pre-approve commands or reroute model traffic. It runs with no telemetry and is meant for three points: vetting a downloaded skill, gating skills and hooks in CI, and auditing an existing setup.

The motivation is real incidents: a USENIX Security 2026 study confirmed **157 malicious skills** among 98,380 from two registries, and malicious npm packages installed Claude Code SessionStart hooks. The author states that a clean scan finds known-bad patterns only and never certifies a skill safe.

For builders: skills and hooks are supply chain. Scan them in CI like dependencies.
