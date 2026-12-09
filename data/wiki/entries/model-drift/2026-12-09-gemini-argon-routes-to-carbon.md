---
title: "Gemini 4 Argon API requests route to Carbon from 15 December, with longer and larger responses"
date: 2026-12-09
theme: model-and-default-changes
evidence: [5ddbc148645538fd]
also: [agent-cost]
---
Google will pull Gemini 4 Argon from AI Studio and route its API requests to Carbon on 15 December, according to a report of Google's notice.

- **Same:** API schema, rate limits and price, $4 per million input and $20 per million output tokens including reasoning tokens.
- **Different:** Carbon can take longer and use more output tokens on complex tasks, so cost per request can rise at an unchanged rate.

Google recommends reviewing output limits and client timeouts, switching explicitly to `gemini-4-carbon`, or moving to `gemini-4-neon` where response time matters more.

A silent reroute behind a stable model name is a behavior change: rerun evals and check timeout and `max_tokens` settings before the 15th.
