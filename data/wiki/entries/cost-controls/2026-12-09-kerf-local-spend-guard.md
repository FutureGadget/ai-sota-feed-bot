---
title: "kerf blocks Claude Code tool calls at a dollar limit using the session logs already on disk"
date: 2026-12-09
theme: hard-caps
evidence: [b96f65aa2dbb1602]
also: [agent-cost]
---
kerf is an open-source local spend guard for coding agents. It reads the session logs Claude Code and Codex CLI already write, prices every message, and enforces limits through Claude Code hooks.

- **Caps:** per day, per session, per project and period, or per command (`kerf guard --max <usd> -- <cmd>`). At the limit, Claude Code's tool calls are blocked.
- **Team rules:** a committed `.kerf.json` can only make limits stricter.
- **CI:** `kerf ci gate --max <usd>` fails a pull request over an AI-cost budget.
- **Attribution:** reports by project, branch, model, day or agent.

Nothing leaves the machine. Blocking works only in Claude Code; Codex CLI and other tools get reporting. Costs are estimates from a bundled price list.
