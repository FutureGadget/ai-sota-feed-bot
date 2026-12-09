---
title: "A fixed verifier caps a self-evolving agent: correct candidates exist but are not selected"
date: 2026-12-09
theme: verifying-the-work
evidence: [410b1c823feeeca6]
also: [agent-planning]
---
As a solver rewrites its own skills and prompts, the share of tasks where *some* candidate trajectory is correct keeps rising, while the accuracy actually delivered lags. On AppWorld the gap between the two widened from 8.7 to 23.8 points over ten rounds of evolution. The paper calls this the Verification Plateau.

Replaying identical candidate pools through different verifiers puts the loss on the selector, not the solver.

The fix, Retrospective Verifier Distillation, trains a lightweight verifier on post-commit execution, test and state evidence, and every verifier update must pass a one-use gate slice. It adds 4.7 points on AppWorld and 4.1 on LiveCodeBench over a prompted pairwise selector.

If you sample several candidates, measure oracle coverage against shipped accuracy before improving the generator.
