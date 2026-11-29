---
title: "AGENTS.md files grew about 70-fold in 15 months, but nothing checks that agents follow them"
date: 2026-11-29
theme: deterministic-boundaries
evidence: [513a74769bddb766]
---
A University of Washington researcher counted **1.4 million** AGENTS.md files on GitHub on 2026-11-27, up from about 20,000 in August 2025; CLAUDE.md reached 1.1 million. Among the 100 most-starred repos, 52 now carry an instruction file, and agent-written commits to those files rose to 22% since October (excluding one outlier repo).

The post argues these rules are advisory text. It cites studies showing agents follow some rules every time and others never, with compliance falling as a session grows longer. The author's InstructGuard (accepted at ICSE 2027) compiles mechanically checkable rules into checks that run while the agent works.

For builders: treat an instruction file as guidance. Enforce the rules that matter with hooks, tests, or policy checks.
