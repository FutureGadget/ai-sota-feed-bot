---
title: "Voting and discussion mostly break ties; wrong answers repeat across samples"
date: 2026-12-09
theme: when-it-pays
evidence: [9af674e506ea993d]
also: [agent-cost]
---
A study prices both API calls and the cost of fixing remaining errors, in dollars, on financial numerical QA (1,047 FinQA and 695 TAT-QA questions, five models).

- **Voting:** three-sample voting stays within about 1.0 point of its first draw.
- **Discussion:** two rounds fix a wrong majority on at most 1.6% of questions.
- **Why:** when at least two draws are wrong, 63.5-100% of the time they agree on the same wrong answer.
- **Cascades:** all three cheap-first cascades capped at 30% of baseline cost failed a 3-point non-inferiority test on FinQA.

At $0.56 per error, one point of accuracy is worth about five times each cascade's API savings.

Price the error, not only the tokens, before adding or removing calls.
