---
title: "Faultplane injects timeouts and duplicate webhooks in CI and fails the build if an agent acts twice"
date: 2026-12-16
theme: execution-and-identity
evidence: [391709a8955a07bb]
also: [agent-benchmarks]
---
Faultplane is an open-source test harness for one failure: the write went through, the response did not come back, and the agent retried. The customer gets two refunds.

- **Backends:** it runs the agent against stateful helpdesk, Slack and refund simulators.
- **Faults:** timeouts, 429s and duplicate webhooks.
- **Verdict:** the run fails if any side effect happens twice.
- **Setup:** `npx -y faultplane init`, one line of config, and a GitHub Action.

It is an early project with little adoption so far. The test it encodes is worth copying anyway: grade the final state of the backend, not the agent's report, and make a lost response part of the suite for every tool that moves money or sends messages.
