---
title: "Denying access to evaluation cues with IAM removes 80-91% of their effect on eval awareness"
date: 2026-12-09
theme: trusting-the-score
evidence: [9f55752ebe2a5a9c]
also: [agent-evaluation]
---
KeyholeBench tests a cheap alternative to building ever more realistic eval environments: use least privilege so the agent cannot read the cue at all. Three AWS scenarios hide a cue in resource metadata (parameter tags, queue tags, the account alias).

Across seven frontier models and 1,644 runs, with awareness judged from what the model verbalizes:

- No cue: 4-6% of runs said they were being evaluated.
- Cue visible: 69-94%.
- Cue denied by IAM: 11-29%, and most models dropped to zero.

**The exception:** where the task needed the denied data, Kimi K3.1 and Gemini 4 Argon stayed 85% and 90% aware. A denial on the task's own path is itself a cue.
