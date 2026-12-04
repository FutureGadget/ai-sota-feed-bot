---
title: "Gemini API takes new system instructions and tools mid-session without invalidating the prompt cache"
date: 2026-12-04
theme: caching-and-serving
evidence: [4346a676d698d15a, 4423ff500a05e7a8]
also: [tool-use]
---
Google's Interactions API (preview) accepts a `system_input` step at any turn. It carries system-instruction authority and outranks user messages. Because it appends at the turn boundary, every earlier token stays identical and cached. Tool changes go through `added_tools` and `removed_tools` instead of edits to the top-level list; only function tools are supported, not MCP servers.

Both earlier workarounds cost something. Rewriting the system prompt reprocessed the whole history. Sending rules as a user message let users imitate them.

For builders: keep the top-level instruction and tool list fixed for the session and append changes (a deploy freeze, a revoked permission) as steps. The steps also appear in the retrieved trace, which helps audits.
