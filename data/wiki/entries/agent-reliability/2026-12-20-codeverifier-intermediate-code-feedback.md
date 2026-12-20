---
title: "CodeVerifier grades intermediate code states before full test execution"
date: 2026-12-20
theme: verifying-the-work
evidence: [02b827552bed9cea]
---
The CodeVerifier preprint trains a generative verifier to judge evolving code states before final tests, returning a verdict, rationale, and repair-relevant lines. It uses execution outcomes and successful repairs as structured supervision. The authors report that a 9B verifier matches eight extra tests on residual LiveCodeBench errors, while matched-recall execution on the hardest TACO slice was 6.5x slower even with idealized 64-way parallelism. Used as an RL reward, the verifier improved candidate selection and final task success. This could provide feedback when intermediate edits are not yet runnable, but the learned verifier needs its own held-out validation.
