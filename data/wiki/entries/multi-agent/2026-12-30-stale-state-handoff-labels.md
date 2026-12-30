---
title: "Labelling the fresh lookup as more recent stops stale-note commits in agent handoffs"
date: 2026-12-30
theme: shared-context
evidence: [19a685b680c822e6]
---
A paper tests handoffs where a receiver agent gets a stale note plus a fresh lookup. Paired hidden worlds score each decision on wrong commits and completion. Three Qwen models followed the stale record, with 33% to 100% wrong commits. Three closed-weight models committed nothing wrong but completed 0%, 0% and 53% of correct actions.

A worst-case search over 128 designs on four open-weight models found a fix: leave the note untouched, label the fresh lookup "the controller's later read" and add one sentence saying it is more recent. It passed 150 new reservations with no wrong commits on all seven models, and on 5 of 7 further open models.

For builders: zero wrong actions can mean the agent refuses to act. Score completion too.
