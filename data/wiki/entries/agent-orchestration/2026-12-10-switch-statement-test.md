---
title: "If you can draw the flowchart before the model runs, you have a pipeline, not an agent"
date: 2026-12-10
theme: code-driven
evidence: [4d48de786aab0c06]
also: [agent-cost, agent-reliability]
---
An engineering essay describes a sports-media transcript pipeline that ran on LangGraph until the framework was removed for `asyncio.gather` with one bounded semaphore.

- **The test:** if code, not the model, picks every branch, the system is a deterministic pipeline with LLM leaf calls. Agency is warranted only where the next step depends on a judgment the model has not made yet.
- **Cost effect:** owning prompt assembly let the expensive game context be written to the cache once and read by the other eight calls at a tenth of the price.
- **Symptoms of misuse:** paths you cannot predict from code, a token bill the loop decides, and no reliability date.

One author's account, no published metrics. For builders: apply the flowchart test per region of the system.
