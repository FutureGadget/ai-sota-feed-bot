---
title: "Strands Evals tunes harness settings automatically, raising pass rate while cutting tokens"
date: 2026-12-22
theme: harness-and-context
evidence: [629fb4bc69ce50bd]
also: [agent-evaluation]
---
AWS added harness optimization to Strands Evals. It tunes instruction prompts and parameters such as context-summarization thresholds to maximize a target objective under constraints. AWS (vendor-reported) applied it to a baseline agent and improved both pass rate and token usage on τ²-bench telecom and other benchmarks.

For builders: harness settings are a search space with an eval as the objective, so token budget can be a constraint of that search rather than a hand-tuned afterthought. Check that the tuned settings hold on tasks outside the optimization benchmark.
