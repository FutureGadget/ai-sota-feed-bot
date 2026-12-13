---
title: "B-MEM checks each retrieved skill against a belief about task state before the agent follows it"
date: 2026-12-13
theme: recall-and-curation
evidence: [3e79fc3c6de21e59]
also: [tool-use]
---
Retrieved skills pasted into context lead agents to follow procedures that are unnecessary or infeasible. B-MEM keeps a natural-language belief about the environment and task progress, inferred from past actions and observations. It uses the belief to judge each retrieved skill's applicability and utility, then adapts the useful parts into execution guidance.

Paper-reported:

- **Inference only:** highest success among compared methods on ALFWorld and WebShop, with the fewest environment steps on average.
- **With RL training:** 98.8% average success on ALFWorld and 90.3 on WebShop.
- **In a production-grade CLI agent:** better SkillsBench results with skills retrieved in the wild.

For skill libraries, the gate between retrieval and use matters as much as the retriever.
