---
title: "TMerge merges forked agent workspaces by replaying tool calls and reusing unchanged model replies"
date: 2026-12-10
theme: parallel-coding-agents
evidence: [bcbb126a69565177]
also: [scalability]
---
Running each agent in its own fork of a workspace avoids contention, but the forks must be merged. **TMerge** merges an agent's work by re-executing its cheap tool calls on the latest committed workspace.

- **Validated replay:** each recorded model reply is reused when its rebuilt input is unchanged; the model is called again only where the input changed.
- **Guarantee:** results are as correct as serial execution.
- **Result:** on 40 task groups from OSWorld, WorkBench, AppWorld, TerminalBench and WebArena, it beat serial execution by 32% on average and existing approaches by up to 61%.

For builders: this is optimistic concurrency for agents. Record tool calls and model replies per fork, and a conflict costs a partial replay instead of a redo or a hand merge.
