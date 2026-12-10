---
title: "CATCH: context routes that commit before the question is known keep 0-26% of the state a later action needs"
date: 2026-12-10
theme: long-horizon-and-subsystems
evidence: [684924110d5a2da3]
also: [context-compaction, agent-memory]
---
**CATCH** tests context management the way agents face it: each route commits what stays accessible *before* a late probe is revealed. Items are counterfactual pairs that differ in one necessary event, and a route scores only when both variants recover the right state and action.

Across fourteen routes and 32K-128K-token trajectories:

- **Availability:** pre-probe active-context routes reach 0-26.3%; retrieval over raw history after the probe reaches 81.3-98.8%.
- **Readout:** on semantically hard items, lexical and dense retrieval fall to 13.8-21.3%, while one generated-query route reaches 86.3%.
- **Actionability:** structured-memory routes recover the state far more often than the state plus the correct action.

For builders: keep raw history retrievable behind any compaction, and store the decision rule with the fact.
