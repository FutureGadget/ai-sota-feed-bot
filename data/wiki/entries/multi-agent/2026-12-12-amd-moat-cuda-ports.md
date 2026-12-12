---
title: "AMD's five-role agent pipeline built 127 CUDA-to-ROCm ports, with a person approving every upstream PR"
date: 2026-12-12
theme: production-evidence
evidence: [86163f5338f77bef]
also: [agent-reliability]
---
MOAT drives Claude Code or Codex through five roles per project: intake, planner, porter, reviewer, validator. By 2026-11-30 (AMD-reported):

- **Output:** 587 repos screened, 127 ports passing the project's own tests on AMD GPUs, 119 upstream PRs, 38 merged.
- **Cost:** about 111M agent tokens and 1,992 failed builds.
- **Validation:** a compile is not evidence; a port passes only when tests run on 64-lane, 32-lane and Windows GPUs, and any change re-runs every gate.
- **Human fence, enforced by tooling:** agents cannot create a fork, clear a license, waive a gate or post upstream.

Lessons go into a shared, reviewed `cuda-to-rocm` skill that every role reads first. It now holds 93 runtime fault patterns.
