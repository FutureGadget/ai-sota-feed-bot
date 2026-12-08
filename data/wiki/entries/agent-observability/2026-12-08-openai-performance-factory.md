---
title: "OpenAI's regression-triage agents found 600+ root causes; a manual review rated 70% accurate"
date: 2026-12-08
theme: agentic-rca
evidence: [08c028cf10721174]
also: [multi-agent]
---
OpenAI's Performance Factory starts a Codex session when a ChatGPT performance alert fires. It tracked more than 1,700 investigations and identified over 600 root causes in about three months.

The mechanics:

- A task service and dispatch loop assign work; workflows are config files plus Markdown that name states, transitions, and human steps.
- Agents run under scoped service identities with access to metrics, logs, traces, and profiles.
- Event subscriptions pause a task for review, CI, or deploy, then resume it.
- After a fix deploys, a second agent checks the baseline; a miss reopens the investigation.

Single agents gave plausible causes without causality, so a separate session now challenges each diagnosis. In a manual review of 100 suggestions, 70 were accurate.
