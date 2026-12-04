---
title: "DP-Bits gives each untrusted source a bit budget, bounding how far it can steer an isolated planner"
date: 2026-12-04
theme: harness-controls
evidence: [112166cb3905f181]
---
Secure-by-design agents isolate the planner from untrusted data and lose utility. Recent designs pass the planner hints about the data, with no bound on their influence. In DP-Bits the planner asks a reader model multiple-choice questions and predicts each answer. An answer may deviate from the prediction only by a bounded factor, and the source is charged more bits the less the planner expected the answer.

On AgentDojo and AgentDyn, the authors report that DP-Bits with Qwen3.8-27B keeps much of an undefended agent's utility, while adaptive attacks break hint methods that lack a bound. Stronger models solve more tasks at the same budget.

For builders: the security-utility trade-off becomes a per-source number you set, with a guarantee by construction. The abstract gives no utility figures.
