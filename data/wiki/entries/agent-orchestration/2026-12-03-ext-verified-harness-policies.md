---
title: "Agents write harness policies through typed hooks; an SMT verifier proves each one before it loads"
date: 2026-12-03
theme: harness-choice
evidence: [93d76462df70b8ca]
also: [context-compaction, cost-controls]
---
UT Austin's ext lets agents tune their own harness, such as when to compact or how much to reason, through typed hooks in a restricted language. Before any policy loads, a Z3 verifier proves it obeys built-in and operator rules for every valid input. It wraps Claude Code without source changes.

Across 550+ runs it recorded zero rule violations and held a $0.30 budget in all six runs of a 1.2M-token task, where Exo overspent in two. On a 200K-window audit where vanilla Sonnet 4.6 aborted from compaction thrashing, ext scored 199/204 and 204/204. A reusable policy took Opus from 14/27 to 22/27 coding solves at the same cost (author-reported; code not yet released).

For builders: self-tuning harnesses are safe when the hook surface is narrow enough to verify.
