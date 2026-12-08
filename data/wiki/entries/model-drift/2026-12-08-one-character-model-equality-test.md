---
title: "A one-character-per-response test can audit whether an API serves the advertised model"
date: 2026-12-08
theme: serving-runtime-drift
evidence: [b066ca1cc1b4bbef]
---
Users of third-party model APIs rarely have direct evidence that the served model is the advertised one. Existing black-box equality tests need many queries, long generations, or a costly query-optimization stage.

This paper's test asks the candidate endpoint and a trusted reference to output one symbol from a fixed alphabet, many times. The two empirical distributions are compared by total variation distance with a paired permutation test. The authors evaluate cost against statistical power on same-model and different-model pairs and report strong detection at substantially lower cost than prior methods; the abstract gives no figures.

Each probe bills one output token, so the check is cheap enough to run on a schedule against a provider. It requires a reference deployment you trust.
