---
title: "Anthropic routes PR approval by classified change type and tunes review on real incidents"
date: 2026-12-09
theme: merge-gates
evidence: [6a0d7f925498f5a4]
also: [agent-evaluation]
---
With PRs doubling about every 45 days, Anthropic stopped requiring a human on every change (vendor-reported). From June to October it landed over seven times as many changes while the revert rate fell by about two thirds.

- **Policy:** Claude Approvals is a deterministic layer. Classifiers detect the kind of change, and policy says who must approve it, per change type, not per file.
- **Re-approval:** required only when a PR's intent or shape changes after approval, not on every push.
- **Eval:** review comments were too subjective to build on. The eval set is changes that caused user-facing issues; Code Review caught close to 80% of them by late September.

An AI reviewer alone does not help if a person still approves everything.
