---
title: "Under prefix caching, a lazy schedule for removing dead tool output stays within 7% of optimal cost"
date: 2026-12-18
theme: curating-the-working-set
evidence: [36c4383f3924dd80]
also: [agent-cost]
---
Stubbing out old tool results saves tokens, but each edit breaks the prefix cache and forces everything after it to be recomputed. A preprint separates **marking** dead content from **sweeping** it, and treats sweeping as rent-or-buy: dead tokens pay cache-read rent every call; a sweep pays to recompute the rest.

- **LazySweep** sweeps once accumulated rent reaches the current recompute price.
- **Across 7,215 sessions and seven price ratios:** within 6.8% of the hindsight optimum; tuned fixed schedules were up to 13.5% off.
- **Live on SWE-bench Verified:** same solve rate within 2 points, while eager masking paid **1.6-2.3x** more for input.

Masking every turn can raise cost; time edits to the cache price.
