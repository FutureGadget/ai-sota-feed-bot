---
title: "GAIT flags agents whose permitted actions stop matching their declared task, at 0.3% false alarms"
date: 2026-12-13
theme: model-defenses
evidence: [d2c334dea6234185]
---
Permission checks pass a hijacked agent as long as each call is allowed. GAIT tests the whole session against the declared task. A world model trained self-supervised on honest agent traffic scores each move under the declared objective and under alternatives. The likelihood ratio accumulates in an e-process, which bounds the false-alarm probability over the session.

On simulated tool-using agents (paper-reported):

- **Caught:** 71% of misuse through permitted calls, 100% of unrequested changes and 94% of misuse on unseen task types, at 0.3% false alarms.
- **Weakest:** mid-session hijacks, at 43%. Task-specific detectors still win in-distribution.

It needs honest traffic to train on and a declared objective per session. Code, models and benchmarks are released.
