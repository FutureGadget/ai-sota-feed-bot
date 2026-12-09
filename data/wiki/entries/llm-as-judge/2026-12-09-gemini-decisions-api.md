---
title: "Gemini Decisions API scores up to 1,000 questions per request, but a choice always picks an option"
date: 2026-12-09
theme: structured-verdicts
evidence: [879aff072d4c0207]
also: [agent-cost]
---
Google's `gemini-decision-1` answers yes/no, choice and rubric questions against one shared multimodal input in a single forward pass, returning calibrated probabilities instead of text. Google reports 150-250 ms median latency and bills $0.10 per million input tokens with no output charge.

Limits that shape a grader or router built on it:

- **No abstention:** a choice question spreads probability over the supplied options. In hands-on tests, off-topic inputs were routed with 0.64-0.84 confidence until an `other` option or a separate yes/no scope check was added (the scope check scored them 0.01-0.07).
- **Independence:** questions cannot see each other's answers.
- **Plumbing:** no context caching, no Batch API, no tool-call or conversation blocks.

Set thresholds from labeled production traffic, not defaults.
