---
title: "LangChain's raven-1 reads a whole trajectory with a 70M model, then judges a projection of it"
date: 2026-12-16
theme: cheaper-judges
evidence: [fdeaa102d18ad729, 27f57409d37e1e76]
also: [agent-evaluation]
---
LangChain released raven-1, a judge built for agent trajectories, priced to run on every production run. It splits finding the relevant parts from reasoning over them.

- **Projection:** a 70M-parameter model scores the trajectory in 128-token chunks against the evaluation questions. One example shrinks from 23,300 tokens to 1,400.
- **Decision:** a Qwen3.6-35B-A3B decision model with 8 of 40 layers removed answers several questions in one request and returns evidence excerpts that point back into the original history.
- **Vendor-reported, internal benchmark:** 90% of Opus 5.5's accuracy at 450x lower cost.

Truncating a long trace to fit a judge's window drops the evidence; a learned projection keeps it. The benchmark is LangChain's own, so check it against your labelled traces.
