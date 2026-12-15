---
title: "Across 3,700 model reviews, block rate followed the reviewer and its prompt, never who wrote the code"
date: 2026-12-15
theme: merge-gates
evidence: [6208d95e626227cd]
---
Lobu had Claude review Codex's PRs and GPT review Claude's, expecting a model to go easy on its own code. Its review of about 3,700 reviews found no such bias.

- **Block rates:** Opus 5.5 blocked 19% of Opus PRs and 19% of GPT PRs. GPT-6.1-sol blocked 40% and 34% (the GPT-on-GPT cell is 29 PRs).
- **Prompt effect:** requiring evidence for each finding and naming what may block took Claude from single digits to 16-20%. Model versions changed the same month.
- **Precision:** a third model graded 120 blocking findings. Of those it could check, 31 of 33 GPT blocks and 20 of 22 Claude blocks were real bugs.

Lobu made the stricter reviewer the default for all code. Fix the review prompt before swapping the model.
