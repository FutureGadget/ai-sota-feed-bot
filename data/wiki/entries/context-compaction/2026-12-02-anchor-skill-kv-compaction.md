---
title: "Anchor compacts procedural skills into a 4x smaller KV prefix and keeps 59-65% of tool-call fidelity"
date: 2026-12-02
theme: compressed-serving
evidence: [9366519b79858dfb]
also: [agent-cost, tool-use]
---
Skills that package tool schemas and instructions cost context on every request. Existing single-pass KV compaction methods drop or garble tool calls on them. The authors trace this to an **anchoring effect**: training tool-calling after reconstruction erases what reconstruction stored. **Anchor** trains the emitter with on-policy distillation plus a low-weight reconstruction term.

At **4x compaction** it recovers **65.1% and 58.9%** of full-context tool-use fidelity on two backbones, against 5.5-45.0% for four baselines. The new **DomainBench** (716 tasks, 100 skills) scores only tasks unanswerable without the skill, graded on tool name, argument keys, and argument values.

For builders: compacted skills still lose a third or more of tool-call fidelity. Keep exact tool names and argument schemas uncompressed.
