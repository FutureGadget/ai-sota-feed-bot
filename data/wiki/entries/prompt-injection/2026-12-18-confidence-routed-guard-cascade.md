---
title: "A local encoder that defers its least-confident 8% to a remote guard beats both, at 6.6x lower latency"
date: 2026-12-18
theme: model-defenses
evidence: [8539db5679a85ed6]
also: [cost-controls]
---
A preprint cascades UltraBERT-150M, a local encoder, with JEV, a remote decision model, for unsafe-prompt and jailbreak detection. The encoder scores every prompt and defers only its least-confident ones.

- **ToxicChat:** deferring about 8% raised F1 to 83.5-84.8, above the encoder alone (79.8) and JEV alone (81.0). Random routing with the same JEV calls gave 79.9, so the confidence signal does the work.
- **Latency:** mean 256.7 ms to **38.7 ms** per prompt.
- **JailbreakBench:** the encoder alone caught 61.3%; the cascade caught 83.2-85.9% without retuning.
- **Remaining misses:** confident encoder errors on adversarial-suffix attacks, where the remote guard alone is still better.

The deferral budget sets which model owns tail latency.
