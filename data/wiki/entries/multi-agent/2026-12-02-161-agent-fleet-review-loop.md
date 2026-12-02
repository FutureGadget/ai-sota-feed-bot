---
title: "A 161-agent overnight build merged 15 streams cleanly, but its review loop burned 10M tokens unconverged"
date: 2026-12-02
theme: parallel-coding-agents
evidence: [89cefdded3d2dffd]
also: [agent-cost]
---
A practitioner report: 161 Claude agents in nine roles built a Flutter app from an empty repo in **8h10m**. Each path had one owner, builders worked in separate worktrees, and a single integrator was the only writer to `main`, merging in dependency order behind 20 scripted JSON-line gates. **15 parallel streams merged with zero conflicts.**

The review loop failed. Its exit rule required two consecutive rounds with no new blocking findings; seven reviewers per round kept finding 16-37 each round, so it ran six rounds and **~10M of the run's 17.2M tokens** before hitting its deadline. A targeted polish pass then cost 0.67M tokens.

For builders: single-writer integration and path ownership prevent collisions. End review loops on a concrete rule (green gates, no open criticals), never on reviewer silence.
