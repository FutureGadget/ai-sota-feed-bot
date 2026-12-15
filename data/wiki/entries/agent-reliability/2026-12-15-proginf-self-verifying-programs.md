---
title: "IBM's ProgInf compiles each request into a program with checks and per-call retries"
date: 2026-12-15
theme: deterministic-boundaries
evidence: [227cc7531f91ba32]
---
Programmatic Inference moves the check-and-retry loop out of the harness. A LoRA-tuned **Program Generator** writes a request-specific Python program (using the open-source Mellea library) that mixes computation, model calls and checks for stated or implied requirements, such as a word limit or a table total. An untuned **Executor** answers the model calls. A failed check retries only its own call, with feedback, up to a fixed attempt budget.

IBM-reported, on Granite 4.1 across seven instruction-following benchmarks:

- **+4.7 points** at 3B and **+5.3** at 8B over direct answering.
- 3B with ProgInf scores 42.1 against 41.0 for direct 8B.

For checkable constraints, generated checks plus local repair can buy the next model size.
