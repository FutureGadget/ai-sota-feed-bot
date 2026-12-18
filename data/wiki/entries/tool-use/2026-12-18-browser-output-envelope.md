---
title: "Browser agents stall on noisy tool output, not clicks; a byte-budgeted envelope cleared 6 of 9 frictions"
date: 2026-12-18
theme: agent-native-surfaces
evidence: [eecbadea0b73e2b4]
---
Ethos ran two agents (Sonnet 5.5, Gemini 4 Hydrogen) through the same six-task e-commerce research brief across five builds of its browser tool, fixing what each round's traces showed.

- **Baseline:** one call printed about 6 KB, repeating a 1.6 KB OAuth URL three times. Sonnet piped 87% of calls through its own `grep -v`, discarding error lines it needed.
- **Fix:** a field reaches the agent only if it changes the next action, answers the call, or is a required argument. The rest goes to a sidecar file; at most three notices and three warnings per call, 240 bytes each.
- **Result:** six of nine frictions were gone by round two; by round five both agents completed all six tasks.

Treat tool output bytes as a tracked metric.
