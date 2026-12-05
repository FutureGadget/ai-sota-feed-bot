---
title: "Diffing a failed run against a successful one recovers 40% of the loss from swapping to a cheaper backbone"
date: 2026-12-03
theme: diagnosis
evidence: [9fc9bd2c60e28efd]
also: [model-drift]
---
IBM AgMentor's comparison analytics treats a successful run as a demonstration and finds where a failed run of the same task first departs from it, component by component. That points at the earliest behavioral difference rather than its downstream symptoms. Pooling those differences across runs yields recurring failure patterns and proposed fixes that a developer reviews and revalidates.

In the CUGA backbone-migration experiment, trace-guided changes recovered roughly **40%** of the AppWorld performance lost when the frontier model was swapped for a smaller one. Self-comparison also improved run-to-run consistency.

For builders: when moving to a cheaper model, keep the frontier model's passing traces. They are the reference for locating what broke. The method helps with unreliable behavior, not a true capability gap.
