---
title: "Adaptive red-team runs spend a fixed budget on untested attacks"
date: 2026-12-20
theme: adversarial-and-security
evidence: [897230523d3daa77]
also: [prompt-injection]
---
0prompt splits adversarial categories across subagents that share one request budget, rate limit, and concurrency cap. It tracks test lineage, mutates cases that show promise, and produces per-category rates with sample sizes and confidence intervals; findings are minimized into replayable cases. The project says it has only been exercised against a local mock endpoint so far. For builders, keep adaptive probing bounded and preserve each reproducer so a changed prompt or model can be checked against the same failure.
