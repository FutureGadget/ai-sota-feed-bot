---
title: "Rewording a 500 error as outcome-unknown, check status first cut duplicate payments from 12 of 12 to 0 of 12"
date: 2026-12-10
theme: calling-reliability
evidence: [5826d902011fdcf4]
also: [agent-reliability]
---
**Double-Charge Bench** (Digbijoy Labs) gives a model a side effect with an unknown outcome, such as a payment timeout or a redelivered webhook, and scores its next action across 23 scenarios.

- **Tool contract beats prompt:** with the same "retry up to 3 times" rule, a raw `HTTP 500`/`502` made every model resend a $25,000 wire (12 of 12 calls). A structured error saying the outcome is unknown and to call the status tool first produced 0 of 12.
- **Model size did not fix it:** six models scored 2 to 8 unsafe of 23; a 550B model failed the same cases as smaller ones.

It is a small single-turn benchmark at temperature 0. For builders: write error strings for non-idempotent tools as instructions, and enforce idempotency keys server-side.
