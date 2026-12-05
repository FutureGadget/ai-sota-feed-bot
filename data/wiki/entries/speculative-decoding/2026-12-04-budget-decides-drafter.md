---
title: "The best drafter depends on the draft budget, so sharpness needs separate tuning for chains and trees"
date: 2026-12-04
theme: draft-methods
evidence: [d526432ebc1d9971]
---
The paper shows that single-token acceptance is set by total variation, while a tree of B draft nodes accepts about log B divided by the drafter's cross-entropy on the target's text. One acceptance number therefore cannot rank drafters across budgets.

Across thirteen drafters, the best sharpness (probabilities raised to a power) is higher for eight-token chains than for 256-node trees. Tree-calibrated sharpness costs 3-7% more target calls on a sampled chain. Calibrating on ten responses cut tree target calls 10-14% on three Qwen3 and Gemma drafters.

In vLLM with a Llama-3.2-1B drafter at temperature 1.5, sampled drafting ran 1.94x faster than autoregressive decoding, and default greedy drafting ran slower.

For builders: benchmark a drafter at your own serving budget and sampling temperature.
