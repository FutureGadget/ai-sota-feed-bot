---
title: "Evolving a search harness one layer at a time, with the judge locked, cuts tool calls up to 6.9x"
date: 2026-12-11
theme: learned-planning
evidence: [6f6d026603865fc9]
also: [agent-cost]
---
Self-improving search harnesses stumble on silent retrieval failures and noisy judge scores. **SearchEvo** locks three evaluation layers (sandbox, zero-cache gateway, judge) and lets four execution layers evolve in causal order: retrieval tools, evidence memory, loop control, research planning. Each round diagnoses bottom-up from execution signals that do not depend on the judge, edits one layer, and passes a three-state acceptance gate, on practice tasks only.

With frozen DeepSeek and Qwen backbones (author-reported):

- **DRACO:** up to 10.1 points over the strongest of six external harnesses.
- **Efficiency:** up to 6.9x fewer tool calls and 57% lower end-to-end cost.
- **Transfer:** harnesses evolved on DRACO gained up to 15.9 points on ResearchRubrics, unchanged.

For builders: freeze the grader before anything edits the harness.
