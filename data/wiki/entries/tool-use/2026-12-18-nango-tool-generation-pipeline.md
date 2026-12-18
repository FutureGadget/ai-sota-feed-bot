---
title: "Nango's staged agent pipeline shipped 17,000 API tools in three weeks, splitting research, design and build"
date: 2026-12-18
theme: discovery-and-definitions
evidence: [1e8e6c5b1ed1fb01]
---
Nango generates prebuilt agent tools for 1,800+ APIs. Its first pipeline, one engineer driving coding agents on a laptop, grew the catalog from about 800 to 8,000 tools in six months.

It broke down on three points:

- **Live testing:** test accounts for every API were hard to get; one trial auto-upgraded and tried to charge $9,600.
- **One agent did everything,** rereading the same API docs for each tool.
- **A generic PR bot** lacked context to judge each tool's scope.

Version two runs four stages, each with its own agent team and approval step, on EC2 with Hatchet for retries and checkpoints. API research catalogs every endpoint as JSON Schema first, reading OpenAPI files directly when available. It shipped **17,000 tools in three weeks** (vendor-reported).
