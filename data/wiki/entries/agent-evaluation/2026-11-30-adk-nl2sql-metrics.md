---
title: "NL2SQL agents need result-set checks plus a judge so valid query variants are not marked wrong"
date: 2026-11-30
theme: grading-trajectories
evidence: [bd765e599faaf5c5]
also: [llm-as-judge]
---
A Google Cloud guide builds a custom semantic SQL evaluator in ADK for NL2SQL data agents. It combines three signals: the agent's tool trajectory, a deterministic comparison of returned result sets, and an LLM judge for cases where different SQL is equally correct.

For builders: exact-match on SQL text penalizes valid rewrites, and a judge alone accepts plausible wrong queries. Run the query and compare results first, then use the judge only for the residue that rows cannot decide.
