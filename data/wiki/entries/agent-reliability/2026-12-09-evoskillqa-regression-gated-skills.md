---
title: "A failure may propose a skill edit but only replay over old cases admits it"
date: 2026-12-09
theme: merge-gates
evidence: [5ea55b863a6919e6]
also: [model-drift]
---
An accepted edit to a shared skill library becomes shared state, so a repair for one failure can break cases that used to pass. EvoSkillQA builds each change as an isolated candidate library version and replays it over target, held-out same-family, historical, adjacent and general cases before committing.

On a 135-skill library built from 1.28M Alibaba Cloud support queries:

- Rewriting the whole skill against the failing case alone repairs slightly more triggers (96.67% vs 94.72%).
- The gated approach halves historical regression, 10.58% to 5.10%, and lifts overall replay pass from 88.35% to 94.05%.
- On a 400-query human-reviewed set, hallucination falls from 5.00% to 1.75%.

Treat skill edits like code: a regression suite decides, not the bug report.
