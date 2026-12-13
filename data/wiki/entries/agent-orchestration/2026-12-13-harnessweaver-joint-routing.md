---
title: "HarnessWeaver adapts model choice and harness components together, with no weight training"
date: 2026-12-13
theme: harness-choice
evidence: [8e92fd8cd72253e1]
also: [agent-cost]
---
HarnessWeaver treats a model-plus-harness assembly as the unit that improves. At task time a Weaver picks an executor model and compatible components from a typed pool, using accumulated evidence. Between rounds it proposes model, harness or joint revisions, admitted only after execution-based validation.

Paper-reported, on ALFWorld and Omni-MATH:

- **Success:** macro-average first-encounter success rose from 31.5% to **56.8%**, 17.7 points above ACE with the default 9B executor.
- **Joint beats single:** the full system beat harness-only and model-only variants, and cut online tokens on Omni-MATH by 65.5% and 21.9% against them.

Routing and harness tuning are usually separate projects. This is evidence for tuning them against the same validation runs.
