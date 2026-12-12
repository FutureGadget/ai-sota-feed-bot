---
title: "Uber's internal app platform is one MCP server: agents build, stage, browser-test and publish apps through it"
date: 2026-12-12
theme: servers-in-production
evidence: [a4964507280bdaef]
also: [tool-use]
---
Vibe, Uber's platform behind 30k AI-built internal apps, is an MCP server plus agent skills. It acts as web server, router to Uber's other MCP servers, skill host, test harness, access control and observability. Any agent that loads skills and calls MCP tools can build on it.

- **Tool count:** Uber worried agents would get lost in 66 tools; it reports current agents choose among them without trouble.
- **Verification:** before publishing, the agent pushes to one of 11 staging slots and runs end-to-end tests in a headless browser.
- **Rollback:** every publish is versioned, so anyone can merge without review; an app that needs stricter control moves to git releases.

Data queries that timed out on page load became scheduled Airflow jobs the agent writes.
