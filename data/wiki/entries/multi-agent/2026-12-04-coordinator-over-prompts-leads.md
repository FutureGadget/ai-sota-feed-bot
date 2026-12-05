---
title: "A coordinator that prescribes the path makes lead agents hesitant and has them execute untested guesses"
date: 2026-12-04
theme: shared-context
evidence: [918b7731398dd339]
also: [agent-orchestration]
---
A practitioner runs a coordinator session (Opus 5.5) that writes assignments for lead agents. Reviewing its own prompts, the coordinator found it had prescribed steps, restated house rules already in `AGENTS.md`, and written a hypothesis as the goal.

One assignment said to split two large files so pushes would run fewer checks. The lead did exactly that, and a typical commit still triggered all 57 check areas: the assumed 90% of affected commits measured 43%. Three leads also stopped to ask for decisions inside their own scope. Two assignments ending "the way is yours" had leads measure first and find things the coordinator missed.

For builders: delegate the measurable goal, mark suspicions as optional, and keep standing rules in one file. This is one person's account.
