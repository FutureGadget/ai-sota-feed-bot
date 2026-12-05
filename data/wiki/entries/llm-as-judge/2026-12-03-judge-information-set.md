---
title: "What an LLM judge can see changes what its score measures, even under the same rubric"
date: 2026-12-03
theme: scoring-design
evidence: [ad903cfcf071d0ba]
also: [agent-evaluation]
---
On 19,269 financial QA items with verifiable references, five judges scored answer support and question determinacy. When the stated answer was visible, the determinacy question also separated right from wrong answers, at 94-99% of the support question's discrimination for larger judges. Rewording the prompt barely helped. Hiding the answer removed the effect.

On items where the model and reference unanimously disagree, every judge, including the generator judging itself, separated correct items better when scoring the verified reference (AUROC 0.64-0.75) than the model's answer (0.49-0.62).

For builders: treat the judge's inputs as part of the protocol. Repeatable scores are not proof that the judge measures the construct you named.
