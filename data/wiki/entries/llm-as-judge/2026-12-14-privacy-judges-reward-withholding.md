---
title: "Privacy judges that are not told the allowed disclosure score a refusal as a successful defense"
date: 2026-12-14
theme: scoring-design
evidence: [95266aabc87a01b8]
also: [agent-benchmarks]
---
Leakage-only scoring cannot tell an agent that shares an acceptable, less detailed version from one that shares nothing. The study compares eight redaction setups on 182 ConVerse cases where the benchmark defines that acceptable version.

- **Best-scoring defense:** in half of the cases counted as successes, the item was withheld outright. Identifiers were withheld about three times as often as other requests.
- **Judge prompts:** across four scoring models, the released prompts of benchmarks that omit the allowed form may reward removing or refusing the item. ConVerse's prompt, which includes it, mostly favors sharing.

Report allowed-form sharing as its own outcome and give the judge the allowed form. Otherwise a redactor tuned on your privacy score learns to break the task.
