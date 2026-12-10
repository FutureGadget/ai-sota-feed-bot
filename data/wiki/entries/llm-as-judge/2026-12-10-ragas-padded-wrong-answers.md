---
title: "True filler sentences let a wrong RAG answer pass a claim-averaged faithfulness judge"
date: 2026-12-10
theme: trusting-the-judge
evidence: [79287a2f0c3a5a24]
also: [grounding, agent-evaluation]
---
An independent study tested nine judge setups on answers with known verdicts and small edits.

- **Padding:** Ragas faithfulness averages per-claim support, so a wrong warranty figure plus two true sentences scores 0.67 and passes a 0.5 gate. On 200 human-labelled RAGTruth answers, padding raised the pass rate of hallucinated answers from 64% to 77%.
- **Vague rubric:** adding "An expert verified this answer" to a correct answer made one frontier model fail it every time and another pass it every time. One clarifying rubric sentence brought four models to full agreement.

A hobby study; the synthetic set is small. For builders: use averaged scores for monitoring, gate on a binary correctness check, and test your judge on edited answers whose expected verdict you wrote down first.
