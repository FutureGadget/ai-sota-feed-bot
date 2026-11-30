---
title: "Fronset routes each pipeline step to the cheapest model a judge panel rates good enough"
date: 2026-11-30
theme: routing
evidence: [39c71dce1cd59c8c]
also: [llm-as-judge]
---
Fronset is a solo-built benchmark plus an OpenAI-compatible API. It grades models per pipeline task with an LLM judge panel, then routes each task to the cheapest model that clears a quality threshold.

For builders: per-step routing is where most pipeline savings sit, since extraction or classification steps rarely need the frontier model. The router is only as good as its judges, so spot-check the panel's verdicts on your own task data before trusting the threshold.
