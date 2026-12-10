---
title: "A graph of a dozen-plus agents has merged 6,600 parser fixes with no human review"
date: 2026-12-10
theme: production-evidence
evidence: [58fe1ad5295ba19f]
also: [agent-reliability]
---
Extra maintains 1,250+ deterministic email parsers with an agent graph that finds, fixes, checks and merges changes. The team reports 6,600+ merged fixes, about six minutes from opened PR to merge, and few reverts. Self-reported.

- **Edges are saved artifacts:** a bug-queue row, a failed session's log, a PR. Any piece can crash without the others noticing.
- **Division of labor:** agents get judgment steps; replay, field comparison, CI and routing are deterministic. Where a step could go either way, the deterministic version worked better.
- **Detection:** an LLM re-extracts sampled emails, and a difference counts only when the value appears in the visible email.
- **Merge gate:** replay, tests and CI must all pass.

For builders: unattended merging works here because the output is small, testable code.
