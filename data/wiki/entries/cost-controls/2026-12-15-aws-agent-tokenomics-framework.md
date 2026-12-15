---
title: "AWS's Agent Tokenomics reference checks a user's quota in a hook before every model call"
date: 2026-12-15
theme: hard-caps
evidence: [7afc06f0f0eeb0cb]
also: [agent-cost]
---
AWS open-sourced the Agent Tokenomics Framework for Bedrock AgentCore. It starts from one fact: billing data lags by hours, so a runaway loop spikes before an alarm fires.

- **Enforcement in the loop:** a Strands `BeforeModelCallEvent` hook checks per-user daily and monthly quotas, a per-minute throttle, per-agent ceilings and a per-session budget before each call. A tripped limit stops the run and names itself.
- **Attribution:** each turn publishes tokens, model ID and dollar cost to EventBridge, then DynamoDB, for spend by agent, user and window.
- **A/B benchmark:** replays the same conversations with cache placement, context management, routing or prompt changes toggled by feature flag.

AWS publishes no savings figures for the sample app. Treat it as a design to copy.
