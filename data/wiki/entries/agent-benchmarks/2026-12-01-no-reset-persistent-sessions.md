---
title: "Agent success drops when one session runs up to 40 tasks in a row; training in such sessions narrows the gap"
date: 2026-12-01
theme: long-horizon-and-subsystems
evidence: [8bfaf06bd0bd34ec]
also: [agent-memory]
---
No Reset evaluates agents that solve up to 40 tasks in one persistent session instead of a fresh environment per task, and finds success falls as the sequence grows. Sequential RL, which trains agents in such sessions, narrows the gap on GAIA2 and SWE-Bench Pro.

For builders: long-lived agents accumulate state that reset-per-task benchmarks never test. If your agent keeps one session across many requests, evaluate it that way.
