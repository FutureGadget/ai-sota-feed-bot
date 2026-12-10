---
title: "Databricks: 82% of its coding-agent sessions ran on a frontier model while 12% needed one"
date: 2026-12-10
theme: routing
evidence: [4114b1da46be1c4b]
---
Databricks reports that its **Unity Gateway Smart Router** cut internal coding-agent cost by up to 50% with no drop in code quality. All numbers are vendor-reported.

- **Usage gap:** 82% of sessions ran on a frontier model; only 12% required the most capable one.
- **Offline headroom:** routing across the 17 latest models raised achievable task success from 72.6% to 87.6% and cut cost per task from $3.61 to $0.35.
- **Staleness fix:** an agent research loop re-tunes the routing recipe when a new model ships; one 40-hour run produced ten candidates that beat the production router.
- **Tuning data:** internal engineering tasks, because public coding benchmarks saturate.

For builders: a router decays as models ship. Budget for continuous re-evaluation on your own tasks, or the savings disappear.
