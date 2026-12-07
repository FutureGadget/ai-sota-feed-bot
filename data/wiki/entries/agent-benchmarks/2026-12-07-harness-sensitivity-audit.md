---
title: "Changing one harness setting at a time shows agents fill unknowable fields in 94-100% of runs"
date: 2026-12-07
theme: harness-effects
evidence: [85c874464c825ee8]
also: [tool-use]
---
The Harness Sensitivity Audit changes one harness setting at a time (19 changes in seven categories) and reads task success next to four behaviors: tool route, grounding, verification, and recovery. A change counts only if it moves success beyond rerun noise.

On SOP-Bench across 11 models:

- Thirty look-alike tools listed after the real ones cut success by up to 9 points, and 24 when shuffled in.
- Agents filled fields they could not know in 94-100% of runs.
- Agents said an empty tool result lacked data, then answered anyway. An explicit error made every model re-query more often.
- A short re-query rule recovered 57-70% of success lost to transient empty results.

Effect sizes differ by model and task, so run the audit on your own harness.
