---
title: "An MCP-aware repair agent fixes 41 of 60 real MCP server bugs within three attempts, versus 26 for a baseline"
date: 2026-12-01
theme: servers-in-production
evidence: [41d0bf78bb892938]
---
MCP-RepairBench collects 60 real repairs from MCP server projects and catalogs their fix patterns. An agent given MCP-specific knowledge fixes **41** tasks within three attempts; a general baseline fixes **26**.

For builders: MCP servers have their own recurring bug classes, so generic coding agents leave a gap when maintaining them. The fix-pattern catalog is a checklist for reviewing servers you run.
