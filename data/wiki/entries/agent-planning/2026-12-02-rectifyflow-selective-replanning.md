---
title: "RectifyFlow repairs only the plan steps a deviation touches, halving cloud cost for edge-cloud tool agents"
date: 2026-12-02
theme: verify-and-replan
evidence: [840cbc6dd2d71bb5]
also: [agent-cost]
---
**RectifyFlow** has a cloud model write a structured plan up front, then lets a small edge model execute the dependent tool calls. When execution deviates, it traces the deviation to its source, follows the dependency graph downstream, and repairs only the affected plan steps instead of regenerating the plan.

On BFCL and ToolSandbox it retains **94.6% and 91.8%** of cloud-only performance at about **2.5x and 2.1x lower cloud API cost**, and beats nine baselines by about 1.5x on task performance at 1.3x lower cost.

For builders: in a planner-executor split, full replanning on every error is where the savings leak. Keep the plan as a dependency graph so a failure invalidates only its descendants.
