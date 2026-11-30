---
title: "MAP remaps model-generated SQL to authorized intent in database-backed MCP servers"
date: 2026-11-30
theme: guarding-the-call
evidence: [62ef5154e861b274]
also: [mcp, prompt-injection]
---
Database-backed MCP servers run model-generated SQL with long-lived credentials, and the database cannot check whether a query matches what the user authorized. MAP, an arXiv system, inserts a layer that remaps runtime intent before the query reaches the database, so the check happens on what the agent is trying to do rather than on the credential's full grant.

For builders: a read-write connection string handed to an MCP server is the authorization boundary today. Until intent checks like this mature, scope the database role per tool and keep writes behind a separate, narrower credential.
