---
title: "AmpUp: generic fact extraction costs 20 points against raw logs; goal-directed extraction wins them back"
date: 2026-12-16
theme: architectures
evidence: [80c3c889e2cb36f7]
---
AmpUp, a memory vendor, replies to Hatchery's [SQL-over-event-log argument](/topic/agent-memory#2026-12-07-event-log-sql-search). It agrees that generic extraction loses and disputes that search is enough. All numbers are vendor-reported.

- **Generic schema loses:** on LongMemEval-S, fact extraction from a popular memory system answered 57.4% against 77.7% for the full trace.
- **Goal-directed extraction:** 78.7% at about 1/20th the cost.
- **Search is lossy too:** a keyword list found 451 competitor mentions in 179 sales calls; a hand review found 619.

Its case for precomputing rests on repeat work: over 30 days of its own Claude Code sessions, four in five tasks matched work the memory had seen. Both sides leave open what to materialize, and from what signal.
