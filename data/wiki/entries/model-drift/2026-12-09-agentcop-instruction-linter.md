---
title: "agentcop lints agent instruction files for stale commands, ignored fields and conflicting rules"
date: 2026-12-09
theme: drift-tooling
evidence: [6854685efd35ca7a]
also: [agent-reliability]
---
agentcop is an offline linter for `CLAUDE.md`, `AGENTS.md`, skills, subagents, Cursor rules, hooks and MCP config, with 34 rules. It targets instruction rot that fails silently because the agent follows the file literally:

- **Ignored fields:** `allowed_tools` instead of `allowed-tools` is dropped without an error.
- **Stale references:** a renamed npm script, a moved path, a broken `@import`, `npm install` in a pnpm repo.
- **Conflicts:** "always use X" in one file, "never use X" in another.
- **Triggering:** skill descriptions too vague or too similar for the agent to choose between.
- **Budget:** tokens loaded on every request.

It runs in about a second with no API key, so it fits a CI step next to the code linter.
