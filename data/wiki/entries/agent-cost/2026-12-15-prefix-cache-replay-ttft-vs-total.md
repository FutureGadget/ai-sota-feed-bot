---
title: "Replayed coding-agent sessions: prefix caching cut time to first token 15x but total request time only 30%"
date: 2026-12-15
theme: caching-and-serving
evidence: [efdfadea931e99bb]
also: [agent-latency]
---
Nandana Dileep replayed recorded OpenHands sessions on SWE-bench Verified tasks against a self-hosted model, cache off and on, so both runs saw identical requests. Across 665 tasks in the source data, 96% of input tokens repeat from the previous turn.

On 20 tasks and 536 requests:

- **Time to first token:** 0.62 s to 0.041 s for a typical request.
- **Total request time:** down **30%**. Reading the prompt was only about a third of the time.
- **Where time goes with caching on:** output is under 1% of tokens and 96% of the time.

It is one person's single-trial measurement. The takeaway holds anyway: after prefix caching, generation dominates wall-clock time, so the next gains come from fewer output tokens or faster decoding.
