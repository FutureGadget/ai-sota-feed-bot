---
title: "RL on injected timeouts and malformed or inconsistent tool responses teaches recovery, keeping general skill"
date: 2026-12-18
theme: tool-failures
evidence: [73b51fb80c027f6c]
---
TRIAL sorts tool-response interruptions into three kinds: runtime execution (timeouts), response integrity (malformed output), and content consistency (contradictory data). It then trains with RL on controlled interruptions alongside clean tool-use trajectories.

- **Across three model scales and five benchmarks,** TRIAL beat the base model and a plain GRPO baseline on average.
- **On recovery tests,** it recovered more often and spent fewer extra interactions doing so.
- **Seven out-of-domain benchmarks** showed general-task performance held.

The paper reports no headline percentages in its abstract. Its taxonomy is useful on its own: inject one fault of each kind into your tool test suite.
