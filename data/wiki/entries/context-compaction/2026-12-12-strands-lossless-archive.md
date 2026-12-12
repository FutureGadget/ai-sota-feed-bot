---
title: "Strands keeps a lossless archive behind compaction: 46% fewer input tokens, overflow crashes from 17 to 0"
date: 2026-12-12
theme: curating-the-working-set
evidence: [9a3202b3bb155544]
also: [agent-cost]
---
The Strands harness no longer waits for a context-overflow error to compact. Its defaults:

- **Compress by kind:** a tool result over 1,500 tokens becomes a 750-token head/tail preview; history is summarized at 85% window use, keeping the last 4 turns.
- **Archive:** every block sent to the model is kept in storage, so a preview can be expanded by pattern or line range instead of re-running the tool.
- **Isolation:** each sub-agent gets its own storage namespace.

On all 642 SWE-bench Pro v2 tasks with GPT-5.6, the manager cut input tokens from 553M to 301M and errored trials from 23 to 4; accuracy on non-errored trials moved 0.6 points (Strands-reported). Lossy compaction is safe when the original stays retrievable.
