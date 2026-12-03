---
title: "A prompt-injection filter with 0.95 validation AUROC fell to 0.55 on external benchmarks"
date: 2026-12-03
theme: model-defenses
evidence: [496206a731f68373]
also: [agent-benchmarks]
---
AETHON is a deterministic pre-inference filter: rules plus a calibrated TF-IDF and logistic-regression classifier. It scored 0.9515 AUROC on validation data but 0.5500 macro AUROC across four external benchmarks (7,064 observations). At its chosen threshold it caught 81% of attacks while flagging 69% of benign inputs. It rejected 69.9% of benign NotInject prompts, and the rule layer added no detections beyond the classifier.

For builders: an in-domain score says little about a guardrail in production. Measure false positives on your own traffic and recheck the threshold whenever the input mix shifts.
