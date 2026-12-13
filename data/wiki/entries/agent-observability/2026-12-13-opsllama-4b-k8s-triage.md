---
title: "A 4B local model found the root cause in 14 of 15 Kubernetes incident runs, one fewer than a 27B model"
date: 2026-12-13
theme: agentic-rca
evidence: [1cdcda48e04cd64e]
also: [agent-cost]
---
The opsllama benchmark ran Qwen 3.5 and Gemma 4 models down to 2B parameters on five Kubernetes incidents: an OOM crash loop, Pending pods, a Service returning 503, node memory pressure and GPU exhaustion.

- **Small is enough here:** `qwen3.5:4b` found the cause in **14 of 15** core runs, one fewer than the 27B default, on an 8 GB GPU with a 32,768-token context.
- **Fine-tuned SRE model:** Grafana's O11y-1 Flash (Qwen3.8-27B, Apache 2.0) found the cause in 12 of 13 finished runs. Three runs timed out: the 29 GB Q8 file at a 131,072-token context exceeds 32 GB of GPU memory.

The benchmark is the vendor's own and holds five incidents. It still argues for testing triage on a spare workstation before paying for frontier tokens.
