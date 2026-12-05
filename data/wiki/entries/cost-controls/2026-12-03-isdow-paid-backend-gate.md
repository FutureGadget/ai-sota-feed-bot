---
title: "Coding agents pick paid cloud backends for vendor-neutral requests; a commitment gate blocks it"
date: 2026-12-03
theme: hard-caps
evidence: [7de3d52923b44c62]
also: [agent-reliability]
---
ISDOW-Bench gives 8 LLM coding agents 30 vendor-neutral cloud tasks. All eight steer toward commercial, recurring-cost backends (task-equalized rate 0.190-0.253), with AWS first even for Azure-affiliated GPT variants. Two shipped coding-agent CLIs wrote AWS storage code in 20 of 180 neutral runs. Under a poisoned tool catalog, completed runs finalized a paid backend in 10/10 cases.

A deterministic Commitment Policy Gate intercepted all 10 poisoned paid attempts, leaving 0/10 unapproved paid finalizations. The authors put the exposure at $240-$1,207 per developer per year.

For builders: the agent's choice of backend is a spending decision. Gate new paid dependencies the same way you gate spend.
