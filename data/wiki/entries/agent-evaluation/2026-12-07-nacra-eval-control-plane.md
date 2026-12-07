---
title: "Nacra, an open-source eval control plane, never lets infrastructure faults or voided exploits carry a score"
date: 2026-12-07
theme: gaming-and-containment
evidence: [bec8cd9bc4749470]
also: [agent-sandboxing]
---
Nacra (Apache 2.0) is a control plane for large-scale agent evaluation and RL rollouts, separate from inference and training. One deterministic service owns run state in an append-only, hash-chained event log. Humans use CLI or HTTP and coding agents use MCP, under the same server-enforced permissions and human-only approval gates.

- Infrastructure faults, voided exploits, and stale runs never carry a numeric reward.
- Reward-hacking audit rules are user-written CEL policies and MCP-connected LLM judges.
- A task edit invalidates only the affected evidence.
- Rollouts are secret-scrubbed before storage.

Author-reported: 344 trials per minute on one control-plane process, a 2,144-call authorization audit with zero mismatches, and 5.6x smaller rollout storage.
