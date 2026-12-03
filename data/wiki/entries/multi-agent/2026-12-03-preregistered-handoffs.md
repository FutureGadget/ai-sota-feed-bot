---
title: "Preregistered tests of 8,000+ workflows find no handoff design that holds up; one agent is cheapest"
date: 2026-12-03
theme: shared-context
evidence: [9c25ff1e98a707ba]
also: [agent-orchestration]
---
The study splits a request with joint constraints across parallel subagents and scores the merged plan exactly, with no LLM judge. It varied whether subagents see the full request or a brief, whether they return summaries or structured records, and whether the merger rereads the request. Across seven preregistered layers, 8,000+ workflows and nine models, no interface effect replicated. Rereading at merge helped Qwen3-8B on the original tasks (+5.6 points) but not on fresh ones.

A single agent reading the whole request was never dominated on quality and cost. With GPT-6.1 it cost under a fifth of any parallel design.

For builders: start from one context. Test any handoff design on several task sets before trusting a single-benchmark gain.
