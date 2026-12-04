---
title: "Of 443 open-source LangGraph systems, 67% are fixed workflows or single agents"
date: 2026-12-04
theme: production-evidence
evidence: [d391949ff253f3a1]
also: [agent-sandboxing]
---
The study read the source of 443 LangGraph repositories that ship deployment artifacts and compared it with what each repository claims. 67.3% are fixed workflows or single-agent apps. Of those making an architectural claim, 40.7% overstate how many agents exist.

Deployment rarely matches the logical design. Only three systems give an agent role its own container, and two-thirds of fixed-roster systems hide agents below the outer graph. Multi-agent systems are also more likely to execute model-generated code, often without isolation.

For builders: read the graph, not the README, when you evaluate a reference architecture. Agents that share one container share its blast radius.
