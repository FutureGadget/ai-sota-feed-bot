---
title: "A model-written state index beside a rule-based summary keeps the current decision findable after compaction"
date: 2026-11-30
theme: curating-the-working-set
evidence: [03d9a8c558d2c8c0]
---
`vcc-hybrid` keeps a rule-based summary of compacted messages (no model call) and adds a state index: one line per topic with the **current state** and the number of the message that supports it, e.g. "Release date: moved to Monday (#412)". At each compaction a model rewrites the whole index within about 8K tokens.

The motivating failure is measured: on CompactBench Practice, plain rule-based `pi-vcc` answered "not stated" 2,575 times when the answer was in the conversation, and 2,234 of those came from batches where the agent never opened the source. Search alone also finds the superseded message. For builders: compaction needs to record what holds *now* with a pointer back, not just a shorter transcript.
