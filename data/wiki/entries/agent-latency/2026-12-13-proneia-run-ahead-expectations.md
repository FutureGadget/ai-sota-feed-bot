---
title: "Run-ahead agents attach an expected result to each action and call the model only on a mismatch"
date: 2026-12-13
theme: less-work-per-step
evidence: [f8473c0bd71cf673]
also: [agent-cost]
---
Most agent loops call the model after every tool action, even when the result only confirms what the model expected. Proneia has the model emit a short chain of actions, each with an expectation such as `{"exit": 0, "contains": "passed"}`. Plain code runs the chain and checks each one.

- **On mismatch:** it stops, rolls the workspace back to a git checkpoint, and calls the model with a compact report.
- **Weak predictors:** chains shrink to one step per call for models whose predictions often fail.
- **Measuring it:** a `bench` command compares run-ahead and baseline modes on model calls, tokens, cost and pass rate.

The evidence carries no results, and bench runs execute model-written shell commands unsandboxed. Treat it as a pattern to test, in a VM.
