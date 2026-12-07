---
title: "Scoring the code a run leaves at the step limit reverses which coding model wins"
date: 2026-12-07
theme: trusting-the-score
evidence: [769f7be99a97fd7f]
also: [agent-evaluation]
---
Step-limit charts count a task as solved only if the agent submitted a passing answer within the limit. An agent that runs out of steps still leaves code, and that code often passes the hidden tests.

In a pre-registered test, GPT-5.4-mini and MiniMax-M3 were stopped at 30 steps on 150 held-out SWE-bench Verified tasks under two harnesses. Completion-only scoring put GPT-5.4-mini ahead by 22 and 32 points. Grading the code left behind put MiniMax-M3 ahead by 13 and 20. All four intervals exclude zero.

The authors' tool, CURVE, snapshots the repository after each step for about a third more container time.

If your deployment caps steps, grade what the run leaves at the cap.
