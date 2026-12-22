---
title: "TRMNL's MCP server returned plugin password fields to the model in a no-argument call"
date: 2026-12-22
theme: servers-in-production
evidence: [abef95ae0add9e56]
also: [prompt-injection]
---
A plugin author's responsible-disclosure post reports that TRMNL's new MCP server answered an `IntegrationsShowTool` call made with no arguments with a response that included the plugin's `api_key` field. Once a field is in a tool result, it is in the model's context and available to logs and to any injected instruction.

For builders: filter secret-typed fields on the server side, before the tool result is built, and test each tool's default-argument response for credentials.
