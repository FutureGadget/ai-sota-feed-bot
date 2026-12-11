---
title: "Slack moved its coding agent's loop out of the dev environment and cut the first reply to 8.5 seconds"
date: 2026-12-11
theme: runtime-substrate
evidence: [987c24a2b8f65873]
also: [multi-agent]
---
Slack's agent **Speck** began as the Claude Agent SDK in a sidecar beside one checkout. That tied a session to one environment, blocked cross-repo work, and made each session wait for the environment to boot (Slack-reported).

The rebuild runs the loop in a backend service:

- **Runtime:** an open-source framework, each turn a workflow in a durable engine, models as table rows.
- **Environments:** the model decides which repositories and how many environments a task needs.
- **Identity:** Speck holds no access of its own; each message runs with the sender's GitHub account and MCP tools.
- **Events:** CI results, reviews and merge conflicts arrive as webhooks and start turns.

Median first reply is 8.5 seconds, three times faster. In one December week Speck merged over 5,000 pull requests.
