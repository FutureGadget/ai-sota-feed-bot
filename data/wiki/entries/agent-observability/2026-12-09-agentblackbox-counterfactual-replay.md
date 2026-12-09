---
title: "AgentBlackBox turns failed runs into replay-verified repairs and trains a model to rank them"
date: 2026-12-09
theme: agentic-rca
evidence: [2bf727a0b3c2e096]
also: [agent-reliability]
---
AgentBlackBox diagnoses a failed run, proposes executable repairs, and replays each from a suitable restart point to verify whether it works. Those verified branches train a Counterfactual Agent World Model (CAWM) that predicts which repair will succeed before any is executed.

- With one repair trial, CAWM recovers 84.3-92.4% of the failures that have a successful candidate, on 2WikiMultiHopQA, DBBench and OSBench.
- Across all retained failures the recovery rate is 12-15%, so most failures still have no working repair in the pool.
- At equal budget on 2WikiMultiHopQA it recovers 32 more failures than always applying a final-answer check.

Replay from a checkpoint, not a judge's opinion, is what labels a repair as correct.
