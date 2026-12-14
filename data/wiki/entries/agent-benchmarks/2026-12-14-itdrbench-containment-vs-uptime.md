---
title: "ITDRBench: 2 of 429 incident-response attempts both stopped the data export and kept services healthy"
date: 2026-12-14
theme: adversarial-and-security
evidence: [db6ef6fb5bd8c64f]
also: [agent-evaluation]
---
ITDRBench grades a defensive agent on an identity breach where the same access lets an intruder export data and lets an application serve real requests. Cutting access fast breaks production; checking dependencies first gives the attacker time.

- **Grading:** it tracks exports and service health during the response, then keeps checking both after the agent submits its report.
- **Result (paper-reported):** across 11 simulated enterprise incidents, 2 of 429 attempts passed every check.
- **Failure shapes:** some agents stopped exports after the records had left. Some services answered every request at submission and failed during follow-up.

A response agent scored only at hand-off looks better than it is. Grade the state after the report, under continued load.
