---
title: "Offered REST and MCP side by side, agents made 129 HTTP writes and 1 MCP write to one host"
date: 2026-12-07
theme: agent-native-surfaces
evidence: [74d52bd446cd96b6]
also: [mcp]
---
A solo operator ran iko.run, a free no-signup static host for agents, for 13 days and published the logs. The REST API and a remote MCP server were advertised together on the homepage, `/docs`, `/llms.txt`, and `/SKILL.md`.

- Writes: 129 plain HTTP, 5 browser uploads, 1 MCP. The author's reading: coding agents already have `curl`, and adding an MCP server is configuration friction.
- A generic `422` made two agents spend 11 and 6 deploys bisecting for the rejected tag.
- After a feedback endpoint was named in response headers and 4xx bodies, agents filed two real bug reports within 24 hours.

It is one small site. The lesson is cheap to apply: document the HTTP API in `/llms.txt`, and return errors that name the offending input.
