---
title: "Searching model-per-role assignments at 30% of exhaustive cost recovers most of the Pareto frontier"
date: 2026-12-11
theme: routing
evidence: [ab544f0865562efd]
---
Picking a model for each role in a workflow means comparing whole assignments on quality and cost, and the count grows fast: up to 1,681 candidates in this study. **AgentOpt v0.2**, a framework-agnostic package, tracks usage, cost and latency while it evaluates assignments and recommends a quality-cost Pareto set. Its search, Cost-Coupled Gittins, uses the link between what an assignment costs to evaluate and to deploy to pick the next one to test.

In offline replay on eight benchmarks with two to five roles, stopping at 30% of exhaustive evaluation cost gave 82-100% mean precision and 65-100% mean recall against the reference frontier (author-reported, 20 seeds).

For builders: a static per-role assignment is a search you can budget, before any per-turn router.
