---
title: "Rhema replaces compaction with a model-free transcript digest that drops old tool output"
date: 2026-11-29
theme: skipping-compaction
evidence: [452c3d3db6810334]
also: [agent-cost]
---
A developer building the Rhema harness skips summarization-based compaction. Below a **256 KB** budget the request equals the log. Above it, the old prefix becomes one `<transcript>` message of per-section digests. Each section keeps user text up to 8 KB, at most two assistant previews, and each tool call's command and result, but drops the tool output. Recent messages go unmodified, and the model can `zoom` back to any original message.

The rationale is measured on the author's sessions: tool output was **62%** of tokens and is rarely needed twice. The digest needs no summarizer call, adds no latency, and cannot misstate what happened. A fixed system prompt keeps the cache prefix stable.

For builders: deterministic pruning of tool output is a cheaper first step than LLM summaries.
