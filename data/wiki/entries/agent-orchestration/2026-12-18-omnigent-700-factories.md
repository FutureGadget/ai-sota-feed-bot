---
title: "Databricks runs 700+ agent software factories on a meta-harness, merging 46,000 PRs in a month"
date: 2026-12-18
theme: orchestrator-tooling
evidence: [954c30b6c375af9e]
also: [multi-agent]
---
Databricks reports 700+ "factories" on Omnigent, its open-source meta-harness that runs Claude Code, Codex and other harnesses behind one interface. A factory finds work, does it, checks it, and hands it to a person to approve.

- **Shape:** an orchestrator session splits each task into subtasks for workers, each with its own harness and sandbox. Work is triggered by schedules, tickets, Slack or PagerDuty, and runs as a fixed workflow so agents cannot skip validation.
- **Memory carries across harnesses,** written after each task.
- **Numbers (vendor-reported):** 46,000 merged PRs last month; one reliability factory merged 650+ PRs in ten days, 92% without extra human iteration. An on-call factory root-caused and fixed 65% of alerts.
