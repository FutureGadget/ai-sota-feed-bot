---
title: "A second agent's single instruction, inserted where a run starts failing, repairs long-horizon trajectories"
date: 2026-12-11
theme: verify-and-replan
evidence: [3f013d780885826b]
also: [agent-reliability]
---
Long multi-turn failures start at points nobody can foresee when the task begins, and an agent rarely repairs itself. This method replays a failed trajectory offline around the failure onset, has a separate agent write candidate instruction interventions with best-of-N sampling, and keeps the one that changes the outcome.

One localized piece of feedback near the onset improved success rate and turn-indexed survival on existing long-horizon agent tasks with no stronger model, and at reduced inference cost (author-reported; the abstract gives no figures).

For builders: measure multi-turn reliability as survival over turns, and mine failed traces for the one instruction that would have saved each run.
