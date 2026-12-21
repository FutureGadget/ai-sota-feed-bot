---
title: "GPT-Live-1.2 adds video and delegated work to a continuous voice frontend"
date: 2026-12-21
theme: beyond-the-engine
evidence: [cf7ad457584481b0]
also: [agent-orchestration]
---
GPT-Live-1.2 extends GPT-Live's audio architecture to video. Its frontend can see, listen, speak, and hand requests to a backend reasoning model. The frontend has no direct tool access.

A `speech_eagerness` setting controls how readily the live model intervenes. For an agent platform, the model can handle interaction while the application delegates requests to a backend.
