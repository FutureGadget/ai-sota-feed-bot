---
title: "Activation-probe monitors can move to a new model with a regression fit on a few hundred unlabelled chats"
date: 2026-12-08
theme: drift-tooling
evidence: [b8681c4d1c3f4317]
also: [prompt-injection]
---
Linear detectors on a model's activations flag harmful content, prompt injection, or persona drift cheaply, but each works only on the model it was trained on. A model upgrade means retraining every detector, sometimes on labelled text that is private or gone.

This paper translates them. A ridge regression between the old and new models' activations, fit on a few hundred ordinary chats with no labels, converts each old detector. Across eight models from five families and seven behaviours, a moved detector landed within about 0.02 AUROC of one retrained on all labelled data.

The translator costs about as much as retraining five detectors, so it pays for teams running more than that. It applies only where you can read activations, meaning self-hosted models.
