---
title: "A mandatory spec-plan-review plugin tripled cost per issue and lowered solve rates on stronger models"
date: 2026-12-13
theme: harness-and-context
evidence: [e3db54afed8497af]
also: [agent-orchestration]
---
Randal Olson ran 30 Longtail-SWE and 12 SWE-bench-Live issues (Python, TypeScript, Go) through Codex with three models, with and without Superpowers, a plugin that requires a specification, an implementation plan and a review before coding.

- **Solve rate:** Sol and Terra solved fewer issues with the plugin; Luna solved more.
- **Cost:** median estimated token cost per issue for Sol rose from **$0.75 to $2.19**. Cost rose for all three models.

This is independent support for Anthropic's [harness-ritual numbers](/topic/agent-cost#2026-12-09-harness-rituals-cost). Re-test process plugins per model: scaffolding that helps a smaller model can cost a stronger one both money and accuracy. Results and rerun instructions are published.
