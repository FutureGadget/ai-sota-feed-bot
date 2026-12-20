---
title: "Chicane diverts suspicious web requests into decoys before they reach the app"
date: 2026-12-20
theme: guardrails-and-verification
evidence: [c12de907679754cd]
also: [prompt-injection]
---
Manifold's open-source Chicane reverse proxy can answer rule-matched requests with fictional records or simulate writes without forwarding them to the application. Its observe, shadow, and verify modes let teams compare decoy responses with application logs before enabling rules. In one vendor lab comparison, decoys reduced requests reaching a test site from 4,707 to 27 for Claude Mythos 5.2 and from 288 to 120 for GLM 5.3; each result was one pair of runs. Across 177,019 live requests over seven days, median added latency was 0.1 ms. This is deception and telemetry alongside access controls and patching, not a replacement for either.
