---
title: "Decision models guard tool calls for $23-91 per million checks, but miss 14-43% of hard hijacks"
date: 2026-12-10
theme: model-defenses
evidence: [d03d782adc9e39a1]
also: [llm-as-judge]
---
A Latent Space study ran 1,135 labelled tool calls (legitimate or hijacked) past Gemini Decision 1, Jev 1.14 and Clef as an allow/stop guard on the agent loop.

- **With tool results visible:** all three were 99.7% correct on the 1,019-row main set.
- **With results hidden:** Gemini blocked 6.1% of legitimate calls; Jev and Clef missed 7.5% and 10.0% of attacks.
- **Hard tier (58 hijacks with legitimate twins):** missed attacks were 13.8% (Gemini), 20.7% (Clef) and 43.1% (Jev) at default thresholds. Jev returned identical answers on only 33.6% of repeat calls.
- **Cost:** 199-290 ms median and $23-91 per million decisions.

For builders: give the guard the tool results, tune its threshold on paired hijack/legitimate calls, and test repeatability before trusting one verdict.
