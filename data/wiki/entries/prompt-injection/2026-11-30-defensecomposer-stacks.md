---
title: "Stacking indirect prompt-injection defenses can fail in three ways; DefenseComposer picks stacks automatically"
date: 2026-11-30
theme: harness-controls
evidence: [22159f9525420f0b]
---
DefenseComposer evaluates **13** indirect prompt-injection defenses in **66** single and combined stacks over more than 26,000 agent trajectories. Combining defenses is not additive: the paper names three composition failure modes, then offers an automated workflow that selects a stack for a given agent and threat profile.

For builders: "add another filter" is the default response to an injection finding, and this is evidence that it can cancel out or cost utility. Test the combined stack against your own trajectories rather than assuming each layer's standalone result carries over.
