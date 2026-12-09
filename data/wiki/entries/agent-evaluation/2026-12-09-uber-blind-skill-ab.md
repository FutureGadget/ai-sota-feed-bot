---
title: "Uber gates agent skills on blind with/without comparisons and ablated instructions"
date: 2026-12-09
theme: eval-in-production
evidence: [70d61fe50f0d09dd]
also: [tool-use]
---
Uber runs the same prompts with and without a skill in an isolated environment, then a judge picks the better output without knowing which run used the skill. For a data-warehouse query skill, the skill won 87% of comparisons; runs without it made 13% more tool calls, had six times the tool errors and took 31% longer (Uber-reported, via InfoQ).

Two more checks keep the result honest:

- **Ablations:** parts of the instructions are removed to see whether the skill still helps as models change.
- **Procedure:** the order of skills and tools invoked is inspected separately, because a better answer does not show the agent followed the skill.

Of 5,000+ catalogued skills, about 100 sit in the always-on tier, which the platform team reviews.
