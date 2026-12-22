---
title: "A tool-boundary guard stops agents from overwriting newer state with a stale read"
date: 2026-12-22
theme: deterministic-boundaries
evidence: [781333b38ba5b989]
---
An open-source demo pair shows an agent reporting success while the service state is wrong, and a guard at the tool boundary for each failure. One failure is overwriting newer state after a stale read. Each run is scored from the service's own store with no LLM judge. The author says both demos use one mock service and one model and are not production-ready.

For builders: check state with a version or read-before-write condition at the tool boundary, and score outcomes from the system of record, not from the agent's "done".
