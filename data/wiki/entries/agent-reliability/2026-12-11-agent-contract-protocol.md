---
title: "A session protocol with error signaling and task bounds had zero false commitments where MCP had 27-100%"
date: 2026-12-11
theme: deterministic-boundaries
evidence: [a3d60745f3c82cb0]
also: [mcp]
---
A tool response can be semantically corrupted yet pass transport validation, and the agent then commits a wrong answer with confidence. The paper argues stateless request-response protocols cannot prevent this. Its proof of concept, the **Agent Contract Protocol**, adds three primitives: persistent context handles, structured error signaling, and deterministic task bounds.

With noise injected into tool outputs on APPS, InterCode-Spider, SWE-bench Verified and TravelPlanner, no output committed under ACP failed the execution oracle. The MCP baseline's false commitment rate was 0.27-1.00 depending on task difficulty, even with no injected noise (author-reported). The gap held for GPT-4o-mini, Claude Haiku 4.5 and Gemini 2.5 Flash.

For builders: check tool-backed output against an execution oracle before committing it, whatever the model.
