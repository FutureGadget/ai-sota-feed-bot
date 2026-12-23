---
title: "Harness context-building choices can silently defeat KV caching and inflate agent cost"
date: 2026-12-23
theme: caching-and-serving
evidence: [73edb94e4c86738f]
---
UT researchers tested several popular agent harnesses and found that innocuous implementation choices in how a harness builds and manages context prevent the inference engine from reusing cached computation. They report that harnesses may cost up to 5x what they need to, and built HOpt, a multi-agent system in which coding agents find and fix such inefficiencies.

For builders: prefix-cache hit rate belongs in harness telemetry. Check for volatile content early in the prompt, and fix it before buying a cheaper model.
