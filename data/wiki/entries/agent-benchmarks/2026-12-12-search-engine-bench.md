---
title: "Coding agents build search engines that run, but fail to trade quality against latency or generalize"
date: 2026-12-12
theme: domain-suites
evidence: [6b7410c7dbc17899]
also: [grounding]
---
Search-Engine Bench has 47 tasks across the search stack: building and optimizing retrieval pipelines, training backbone models, and building RAG systems. Agents develop against public validation data and are scored once on private held-out queries.

Across proprietary and open-weight models in common coding harnesses, agents produced executable solutions on most runs. They fell short in four places:

- adapting to task-specific requirements;
- balancing search quality against latency and resource limits;
- using validation feedback;
- generalizing to unseen queries.

A working retrieval pipeline from an agent is a starting point. Hold out queries the agent never saw before you trust its quality numbers. Data and harness are public.
