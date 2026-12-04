---
title: "HeadStart drafts the next block while the current one verifies, adding up to 54 points of speedup"
date: 2026-12-04
theme: draft-methods
evidence: [c2aa55286cb0c67b]
---
Parallel drafters such as DFlash still wait for verification before drafting the next block. HeadStart adds a small probe on the verifier's intermediate layers that predicts the first rejection position and its correction token. The frozen drafter prepares continuations for the likeliest outcomes in one packed pass, and the one matching the final verdict is reused.

Every reused proposal still passes standard verification, so greedy output is unchanged. On seven benchmark suites on a single H200, AR-normalized speedup rose by up to 54 percentage points with DFlash and 44 with DSpark over sequential drafting. The numbers are author-reported.

For builders: the remaining slack in speculation is the draft-verify handoff. Closing it needs a trained probe per target model.
