---
title: "Fusing code steps until a result must be observed cuts CodeAct agent steps 27-78%"
date: 2026-12-18
theme: less-work-per-step
evidence: [ee3f40e000580baf]
also: [agent-cost]
---
CodeAct-style agents stop after each short code block and pay a full model turn at every stop. Fusing blindly removes the stops but makes the agent act on results it has not seen.

ODFuse, a prompt-only change, fuses operations whose inputs are already known and defers any operation that depends on an unseen result.

- **On AppWorld and MCP-Universe with four backbones:** **27-78% fewer steps**, up to 50% lower per-task cost in most settings, at a limited accuracy loss.
- **Over-fusion:** 86% fewer premature actions on average than an agent that always fuses, on the benchmark where that agent errs most.

The rule is portable: end a step only where the next action depends on an observation.
