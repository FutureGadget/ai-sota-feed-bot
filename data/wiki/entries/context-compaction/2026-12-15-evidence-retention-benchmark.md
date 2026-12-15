---
title: "At equal token savings, context compressors kept anywhere from none to all of the evidence an answer needs"
date: 2026-12-15
theme: compaction-safety
evidence: [26c17901f8c4861f]
also: [agent-evaluation]
---
This benchmark gives each case a gold set of the evidence an answer must rest on, holds every compressor to about the same savings, and scores surviving evidence separately from the answer.

- **Marked logs and code:** marker-based filters kept them.
- **Structured records:** record-aware preservation kept them.
- **Facts spread through prose:** no method kept more than about two thirds.
- **Long agent records:** positional truncation kept most, because decisive names recur.

Two failure modes matter for safety. A model-written summary added names the records never contained. A learned token pruner kept few phrases verbatim, yet the agent answered almost as well.

Cases, gold sets and run records are released. Pick the compressor per content type, and measure retention on your own traces.
