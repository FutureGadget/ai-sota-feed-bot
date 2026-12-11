---
title: "A judge 98% accurate on facts got the dialogue outcome right in only 43% of cases, mostly by abstaining"
date: 2026-12-11
theme: trusting-the-judge
evidence: [414dababb147851a]
---
A pilot gave judges explicit rules for four observable outcomes in scripted dialogues, then checked whether verdicts followed the evidence. On 1,152 responses, GPT-4.1 mini judged factual correctness right in 1,126 and the outcome in 496. Unnecessary abstentions were 554 of its 656 outcome errors.

- **Model size trades one error for another:** on 64 judgments the evidence settled, mini abstained on all 64 and GPT-4.1 on 18, but GPT-4.1 made 13 unsupported assertions in 32 judgments with insufficient evidence.
- **Scope rules leak:** on three nested rules over 24 records, all ten of mini's errors were verdicts on records a rule excluded.

This is a small pilot on two topics. For builders: score a judge's abstentions and unsupported assertions separately from its accuracy.
