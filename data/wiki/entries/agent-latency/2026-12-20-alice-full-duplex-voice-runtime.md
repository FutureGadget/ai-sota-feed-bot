---
title: "ALICE holds external writes until a voice user yields the floor"
date: 2026-12-20
theme: beyond-the-engine
evidence: [0444b0eba294ceaf]
---
The Project Alicization technical report describes ALICE, an open-source full-duplex voice runtime that drafts speech speculatively, delays external writes until the user yields the floor, and delegates longer jobs to coding agents over ACP. Its authors report 0.589-second median first audio on answered turns and 90.5% interruption response on Full-Duplex-Bench; these are self-reported results from a technical report. The control pattern matters for voice agents: interrupting audio is not enough if an in-flight tool can still change external state.
