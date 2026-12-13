---
title: "LangChain cut its internal agent's cost per thread 42% with a router trained on its own traces"
date: 2026-12-13
theme: routing
evidence: [7d06ef404ce7a899, 55098e6fa37c1330]
---
Robin, LangChain's internal general-purpose agent, handles thousands of Slack requests a day and sent most of them to a frontier model (Claude Opus 5.5) by default. The team trained a model router on Robin's own production traces and reports a **42%** drop in average cost per thread (vendor-reported), tested against task completion and user experience.

Harrison Chase describes the routing signal as how well specified a request is: open-ended requests go to the frontier model.

The prerequisites are most of the work: production traces, evals that score those traces, and only then a routing decision. Without trace-scored evals, nothing verifies that the cheaper path still completes the task.
