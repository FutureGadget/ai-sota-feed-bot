---
title: "Two Claude Code multi-agent tools finish Web-Bench 1.2-2.0x faster than one session but cost 1.2-1.6x more"
date: 2026-12-02
theme: parallel-coding-agents
evidence: [9f3c30c6417cd986]
---
A small independent study ran Agent Teams, Gas Town, and Orchestrator.inc against one plain Claude Code session (Sonnet 5.5) on three Web-Bench apps: 61 tasks, 245 hidden browser tests, two rounds each.

- Pass rates did not separate the finishers: the control passed 233-234, Agent Teams 230-236, Orchestrator.inc 234-236.
- The two finishers ran **1.2-2.0x faster** and cost **1.2-1.6x more**. The plain session had the lowest cost per passing test in both rounds.
- Gas Town finished neither round (77 and 57 tests) and spent **53-56% of its budget on supervision**, against 4-10% for the others.

The author flags two runs per tool and uneven effort settings. For builders: parallel coding buys wall-clock time, not quality; check supervision share before adopting a dashboard.
