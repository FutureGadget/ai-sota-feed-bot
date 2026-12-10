---
title: "Escrow authorizes tool calls from a fork of the model state taken before any untrusted read"
date: 2026-12-10
theme: harness-controls
evidence: [35f4319b970150e2]
also: [tool-use, agent-sandboxing]
---
**Escrow** is a reference monitor in the serving layer, below the agent framework. It tags each input token by source and holds each side-effecting call once the session has read untrusted data.

- **Release rule:** a fork of the clean pre-read state must name the same targets (recipient, file path). Otherwise the user is asked.
- **Portability:** it uses token-level calls engines already expose, so one controller runs on stock SGLang, vLLM and llama.cpp.
- **Result:** on AgentDojo and AgentDyn, with adaptive attacks, it completed as many tasks as asking on every call, ran no attacker-supplied target unapproved, and asked 15-19% less. Throughput stayed within 12% of the tuned baseline.

For builders: untrusted data may shape when an agent acts, but targets can be checked against the user's request alone.
