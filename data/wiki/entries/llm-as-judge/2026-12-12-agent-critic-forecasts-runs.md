---
title: "An agent critic reading a partial research run forecasts its final score with 30% less error than persistence"
date: 2026-12-12
theme: structured-verdicts
evidence: [e33946bd1e9cc356]
also: [cost-controls]
---
An independent study cut 1,535 five-hour FrontierCS 2 agent runs at minutes 75, 150 and 225, then asked Claude Code to forecast each run from the transcript alone, in a sandbox with no network.

- **Final score:** Opus 5.5 at xhigh effort had a mean absolute error of 5.8 points at minute 75, against 8.3 for carrying the best score forward.
- **Big gains:** a forecast gain above 5 points caught 60% of large gains at 77% precision, but forecasts were pulled toward the mean.
- **Small critic:** Haiku 5.5 got worse at higher effort because it misread the scoring rule in the prompt.

A critic can stop stalled runs early. Check its reading of the scoring contract before you trust it.
