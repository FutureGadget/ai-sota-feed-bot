---
title: "Databricks' SLAyer investigates sub-alert availability dips hourly and opens fixes only for verified causes"
date: 2026-12-18
theme: agentic-rca
evidence: [001c2f7f08ab332e]
also: [agent-orchestration]
---
Databricks built SLAyer to investigate the small Lakebase availability dips that never page anyone. Every hour it files each dip as a case in Postgres, so work survives any single agent session.

- **Separate checkers:** one set of agents proposes a cause, another checks it. The CLI computes confidence from recorded queries, not from the agent's write-up, because agents tended to grab the first error.
- **Engineers confirm or reject each cause;** a fix worker opens a PR only for an unrejected cause with over 5 bad endpoint-minutes in a week. At most three open factory PRs per team.
- **Signatures:** three confirmed cases with one cause become a code-checked shortcut, which cut investigation cost about 35% (vendor-reported).

Every PR still needs human approval; nothing deploys automatically.
