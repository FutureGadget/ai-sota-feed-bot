---
title: "For agentic root-cause analysis, who does the analysis, model or harness, moves results across 30 models"
date: 2026-12-16
theme: agentic-rca
evidence: [a40b0e417c7a8e49]
---
A controlled study asks whether an RCA agent should analyse raw telemetry itself by running code, or audit evidence the harness has already computed. It uses 47 fault-injection cases from three RCAEval microservice systems and three access modes:

- no telemetry;
- a persistent Python sandbox over the raw data;
- read-only tools exposing the metric ranking of BARO, a statistical RCA method, without its final decision.

BARO alone is the non-LLM reference. The authors ran 17 local models from seven families and 13 hosted models.

Their conclusion: performance cannot be attributed to model capability alone, and the split of analytical work between model and harness should be evaluated as a design choice. The abstract gives no per-mode scores, so read the paper before picking a side.
