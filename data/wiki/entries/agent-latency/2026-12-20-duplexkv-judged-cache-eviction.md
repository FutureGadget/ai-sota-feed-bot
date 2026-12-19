---
title: "DuplexKV trains cache eviction against full spoken replies"
date: 2026-12-20
theme: kv-state
evidence: [a87fb56b92d8e01a]
---
In full-duplex speech, KV state grows with elapsed session time, even during silence; eviction can preserve turn-taking while dropping the reply's content. DuplexKV trains an L0 gate under a fixed cache budget, then combines it with attention and recency at inference. Judged Eviction Tuning adjusts the gate using an LLM judge's verdicts on generated replies. The authors report the highest judge score on Full-Duplex-Bench across MiniCPM-o 4.5 and Raon-SpeechChat, with an advantage that grows on longer conversations. This is a research result, not a production comparison.
