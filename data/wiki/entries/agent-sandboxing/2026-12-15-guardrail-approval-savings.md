---
title: "On 1,540 production approvals, the best LLM guardrail skipped 33% but let through 13% of declined calls"
date: 2026-12-15
theme: permission-policy
evidence: [b9d3f056ab720e4d]
---
This study replays 1,540 tool-call approval requests that humans decided on a production agent platform, and asks commercial and open LLMs to judge each one's risk.

- **Strongest model:** skipped **33.2%** of approvals and let through **13.1%** of the requests humans had declined.
- **Zero misses** would have saved almost no approvals.
- **Ranking quality:** AUC up to 0.73. Better than chance, too weak to separate the classes.
- Nearly half the approved requests it held were daily client reports, flagged as external communication as its prompt directed.

Auto-approval by a guardrail is a choice of miss rate. Measure it on your own decided requests, and cut routine volume with explicit allow rules first.
