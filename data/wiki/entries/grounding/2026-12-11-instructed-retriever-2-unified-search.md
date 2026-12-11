---
title: "Databricks trains one search sub-agent model for tables, documents and apps, with a width and depth dial"
date: 2026-12-11
theme: better-retrievers
evidence: [5a2f6b251d194e16]
---
**Instructed-Retriever-2** writes search queries and reranks results across workspace assets, documents and enterprise apps reached through MCP. The main agent calls it as a tool or sub-agent and gets back only top-ranked evidence, so raw results stay out of its context.

Vendor-reported, on Databricks' own cross-domain index: more accurate than GLM-5.3, GPT-6 Luna, Claude Sonnet 5, Qwen3.8-27B and Claude Haiku 5.5 at about half their latency. **Wide & Deep search** runs W parallel search paths of up to D steps each, so an agent chooses how much compute a search gets.

For builders: the pattern is a dedicated fine-tuned retriever on the search path, with the frontier model kept for the answer. Test the quality claim on your own data.
