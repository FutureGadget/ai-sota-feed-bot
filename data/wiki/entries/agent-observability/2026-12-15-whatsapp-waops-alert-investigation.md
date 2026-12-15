---
title: "WhatsApp's WaOps agent finds the exact root cause on 41% of alerts and misleads on 4%"
date: 2026-12-15
theme: agentic-rca
evidence: [870d1cab63ae4fc0]
also: [agent-sandboxing]
---
WaOps investigates infrastructure alerts as they fire across WhatsApp's 100+ services, thousands each month.

- **Speed:** a first analysis in a median of about five minutes. Engineers consulted it on a third of the alerts they opened.
- **Accuracy against independently built ground truth:** exact root cause on **41%**, 65% counting directionally correct diagnoses, misleading on **4%**. It beat a general-purpose agent.
- **Outcome (observational):** alerts where engineers consulted it cleared 32% sooner at the median.

Operational knowledge lives in version-controlled skills that run unchanged across harnesses. Safeguards sit in the platform: a dedicated agent identity, an audited execution environment and human approval for high-risk changes.

The misleading rate is the number to track. A wrong diagnosis costs more than none.
