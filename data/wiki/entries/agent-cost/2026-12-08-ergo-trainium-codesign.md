---
title: "Amazon ships Ergo, an open-weight 1.1T MoE co-designed with its own inference chip"
date: 2026-12-08
theme: cheaper-models
evidence: [11a44669a962ea2a]
also: [agent-latency]
---
Amazon released Ergo, a 1.1T-parameter mixture-of-experts model that activates 55B parameters per token, with a 1M-token context and 128k max output. It was co-designed with Trainium3. Amazon reports it runs 50% faster than Kimi K3.1 Pro at about 10% lower cost, and that a preview Turbo mode on Trainium3SR reaches nearly 5x speed. All figures are vendor-reported.

Weights are on Hugging Face under a bespoke license that lets users run, fine-tune, and redistribute; commenters note it bars removing refusals. Bedrock serves it only through US Geo and Global cross-region inference, not in-region.

For builders, the price and speed claims hold on Amazon's silicon. Self-hosting on other hardware needs its own measurement.
