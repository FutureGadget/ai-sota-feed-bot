---
title: "ESPA pairs local personal-assistant inference with sandboxed data access"
date: 2026-12-20
theme: local-sandboxes
evidence: [ec33e1a8cdb3a3de]
---
The ESPA paper describes an on-device assistant that chunks input, caches experts across device memory, reuses context incrementally, and folds multi-round retrieval into one bounded operation. The authors report running a 1.6T-parameter model on a laptop with a 24 GB GPU and a 748B-parameter model on a 12 GB phone, with sandboxed access to personal data. These are paper results, not proof that consumer deployment is ready; the design couples local inference with explicit data permissions.
