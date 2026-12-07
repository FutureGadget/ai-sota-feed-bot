---
title: "Running an upfront plan and calling the LLM only on anomalies matched ReAct quality at about 40% lower cost"
date: 2026-12-07
theme: verify-and-replan
evidence: [bd81deee614f2140]
also: [multi-agent, agent-cost]
---
A deployed multi-agent assistant for programmatic advertising compared three ways to choose the next agent, over identical agents: an LLM decision at every step (ReAct), one upfront plan, and Reasoning on Demand (RoD). RoD executes the upfront plan and calls an LLM only when rules flag a runtime anomaly or before a consequential hand-off.

On 400 live queries scored by domain experts, RoD matched the quality of continuous reasoning at the cost of upfront planning: about 40% cheaper than ReAct with half the median latency.

Static plans rarely failed in execution. They **overcompleted**, taking actions the retrieved context no longer justified. RoD prevents most of that.

The remaining gap: a semantically wrong plan that raises no runtime anomaly runs to the end.
