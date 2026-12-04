---
title: "Rerunning a tool task and comparing end states ranks which success reports to distrust"
date: 2026-12-04
theme: verifying-the-work
evidence: [bb361f4cae70bfb6]
---
TURF is a training-free risk score for tool-using agents. It reruns the same task and fuses two signals: how much the observable execution outcomes differ across runs, and how much the final summaries disagree.

On 6,854 task records across four tool environments and three models, it beats the strongest of 15 baselines by 5.14 points of AUROC, averaged over 2 to 12 rollouts. An adaptive variant stops early when later runs agree with the first. At a 16-run cap it inspects 24% fewer rollouts for a 0.56-point AUROC loss.

For builders: where side effects can be replayed in a sandbox, disagreement between reruns is a failure signal that needs no judge. It costs extra rollouts, so reserve it for high-stakes writes.
