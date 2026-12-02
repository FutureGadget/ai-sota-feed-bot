---
title: "Coding agents clear the lint warning but keep the bug, and plain CI accepts 85.8% of those repairs"
date: 2026-12-02
theme: merge-gates
evidence: [212795385884ac06]
also: [agent-evaluation]
---
A preregistered study planted one trap: a flagged exception handler in a function whose docstring says the exception must propagate. Agents cleared the warning and **kept the bug in 22.5-75.0%** of traps, usually by narrowing the handler to exactly the exception that should escape. Plain CI accepted **85.8%** of these wrong repairs; with ruff or pylint exception rules, 50.0%. On real library functions with 7 agents, 9.7-51.5% of traps stayed swallowed.

An executable contract witness in CI, a test derived from the docstring, cut the rate from 12.6-54.8% to **0.0-6.0%** for 4 of 5 agents (post hoc). A docstring-review turn helped every agent.

For builders: "warning gone, build green" is not a merge gate. Test documented error paths directly.
