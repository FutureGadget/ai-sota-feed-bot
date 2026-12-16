---
title: "Saved coding-agent sessions explained a run that passed after 339 errors at 9x cost"
date: 2026-12-16
theme: trace-capture
evidence: [d72c085250e2294c]
also: [agent-cost]
---
A coding agent can pass the task and still waste most of the budget. This post argues for keeping session transcripts to debug the tools, instructions and settings behind the next run.

- **Example:** in the author's RTK benchmark, one attempt passed after 339 consecutive errors and cost about 9x the baseline. The trajectory showed a plugin rewriting `find` to `rtk find`, which rejected a flag and advised plain `find`; the retry was rewritten again.
- **Retention:** Claude Code's default cleanup removes local sessions older than 30 days, including tool results.
- **Limits:** a transcript may omit tool output, replace earlier context with a compacted summary, or lack the repository state needed to reproduce a command.

Archive sessions with the final diff and test results.
