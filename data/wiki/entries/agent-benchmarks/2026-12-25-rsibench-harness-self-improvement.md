---
title: "RSIBench: agents revising their own harness gain +8.33 pp on Opus 5 but +0.55 pp on GPT-5.5"
date: 2026-12-25
theme: harness-effects
evidence: [ce5796a29b3b6b60]
---
RSIBench lets an agent revise its open-source Pi harness over several rounds with weights fixed, keeping a revision only if it improves training tasks. The final harness is scored on held-out tasks; "RSI lift" is held-out score minus the initial harness's. Seven models, 100 tasks across Terminal, Environment Learning, Software Engineering and Science.

Paper-reported: Claude Opus 5 gains +8.33 pp; GPT-5.5 gains +0.55 pp, improving on Science training tasks while losing 8.33 pp on held-out tasks. Training-task gains can be overfitting, so judge any self-tuned harness on tasks it never saw.
