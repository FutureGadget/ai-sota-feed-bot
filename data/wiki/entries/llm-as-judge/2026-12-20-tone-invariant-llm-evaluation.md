---
title: "Tone changes destabilize some LLM-based candidate rankings"
date: 2026-12-20
theme: trusting-the-judge
evidence: [483f84b583e7c669]
---
An accepted NiDS 2026 study tested LLM evaluators on candidate profiles rewritten in neutral, polite, and assertive tones. Models often identified high-quality candidates but changed their global ranking when the wording style changed. Weak prompt controls improved consistency across tested models; stronger controls often hurt performance, and some models could not satisfy basic ranking constraints. The authors published their prompts and scripts. Agent teams using judges to rank candidates or outputs should test meaning-preserving style variants and calibrate against human labels before treating a stable score as evidence of a stable decision.
