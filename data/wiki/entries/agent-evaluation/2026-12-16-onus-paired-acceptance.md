---
title: "Keeping the best-scoring agent change accepts pure noise 30% of the time; a paired test cuts it to 0.07%"
date: 2026-12-16
theme: score-validity
evidence: [1e99678e92510011]
also: [agent-reliability]
---
Teams on API models improve agents by changing prompts, skills, tool grants and approval gates. Most self-improvement loops keep whichever change scores best. Onus treats each change as guilty until proven better.

- **Rule:** a change stays only if its target test flips from fail to pass, a pre-registered paired evaluation shows a statistically supported gain, and negative controls still pass. Judges propose changes but never decide.
- **Noise:** on 126 paired evaluations from a chip-design platform, best-score selection accepts pure noise in 30% of single comparisons and 58% for best of eight. Onus accepts 0.07% and 0.81%.
- **Audit:** the rule confirms 1 of 12 previously reported gains. Nine rest on fewer than six differing pairs.

Size an eval so a change can differ on at least six pairs.
