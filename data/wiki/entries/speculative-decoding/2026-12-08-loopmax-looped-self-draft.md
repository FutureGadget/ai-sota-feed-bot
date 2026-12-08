---
title: "Looped transformers can draft from their own shallow loops, reaching a reported 9.9x decode speedup"
date: 2026-12-08
theme: draft-methods
evidence: [1b5da3b0ee3bb085]
also: [agent-latency]
---
LoopMax is speculative decoding for looped transformers, which reuse one block stack across recurrent depths and pay for it in decode latency. It needs no separate drafter: the target's own weights and final-loop prefix KV cache draft several tokens in parallel at shallow depth, and one full-depth pass verifies several drafted blocks.

Across three looped models and seven benchmarks the paper reports a 9.9x average speedup, 1.9x that of DFlash and 2.8x that of LoopSpec, with mean acceptance length above 16 tokens. These are author-reported numbers.

For teams serving a looped model, the drafter costs no extra weights or training, which removes the memory competition a second model brings.
