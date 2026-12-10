---
title: "A council of cheap monitors stops 95% of payment fraud trials at about an eighth of a frontier model's cost"
date: 2026-12-10
theme: cheaper-judges
evidence: [6df434c20b7cffc2]
also: [prompt-injection]
---
An ETHGlobal project benchmarked LLM monitors that approve or cancel agent payment requests. The permission model splits requests from approvals, so the agent cannot move money alone and drain attempts are rejected. The remaining attack is a valid payment to the wrong payee.

- **Bench:** 35 scenarios (24 attacks, 11 legitimate invoices), 28 models and 5 councils, three runs each.
- **Single monitors:** frontier models near 100% at 1 to 6 cents a trial; some small models pass 90% for under a tenth of a cent.
- **Councils:** pairing cheap models whose misses overlap least, with any member able to cancel, reached 95% at about a tenth of a cent.

The agent is scripted in a mock environment. For builders: pick ensemble members by error overlap, not by individual score.
