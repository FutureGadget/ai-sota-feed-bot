---
title: "Liquid AI ships 4-bit-tuned drafters for on-device speculative decoding of LFM3"
date: 2026-12-22
theme: draft-methods
evidence: [67626c11204e8ab4]
---
Liquid AI released LFM3-1.7B-DFlash2 and LFM3-VL-2B-DFlash2, draft models tuned for the 4-bit builds of LFM3 that run on laptops and phones, and validated them with the recommended sampling settings. A small draft guesses several tokens and the target checks them in one pass, so output matches the target alone. Liquid reports up to 4.5x faster decoding (vendor-reported).

For builders: drafters are now tuned to the quantization and sampling settings you deploy, not just to the full-precision target. Measure acceptance on your own prompts and settings before relying on the headline figure.
