---
title: "Across 94K Bash calls in 2026, frontier models chained more commands and each lab grew its own dialect"
date: 2026-12-02
theme: model-and-default-changes
evidence: [1e87aa7c9f8c718f]
also: [tool-use]
---
A coding-agent developer analyzed **4K sessions and 94K Bash calls** across six models used daily in one harness over 2026.

- Chains of 4+ commands went from about 1 in 300 calls to **1 in 16**; over a quarter of calls now chain commands.
- The latest models ran tests in **over 80%** of sessions, up from under half.
- Opus 5.5 nearly stopped using the `read` and `edit` tools in favor of Bash, and spent almost half its wall-clock outside the model, much of it polling CI.
- Dialects diverged: heredocs for Claude, parallel tool calls for GPT, Bash plus codemode for Gemini.

For builders: a model swap changes which tools get called. Re-check tool allowlists, Bash sandboxing, and timeouts when you upgrade.
