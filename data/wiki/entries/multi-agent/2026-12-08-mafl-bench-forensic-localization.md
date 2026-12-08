---
title: "Tracing a bad tool call back through agent hops is now a benchmarked task with 21,200 labelled logs"
date: 2026-12-08
theme: oversight-and-safety
evidence: [089e29b5f668080a]
also: [prompt-injection, agent-tracing]
---
When one agent's writable module is compromised, the payload can cross several communication hops before a downstream agent calls the attacker's tool. This paper frames the post-incident question as three-level forensic localization: which agent was the source, which of its modules was exploited, and which units inside it carried the payload.

MAFL-Bench covers three scenarios, four communication structures, and twelve attacks, with 21,200 interaction logs labelled at all three levels. MATracer answers the question black-box, using log-likelihood queries on a proxy model in a coarse-to-fine cascade. The authors report it beats ten baselines on nearly every configuration and holds under adaptive attacks.

It needs complete inter-agent logs, which is an argument for capturing them before an incident.
