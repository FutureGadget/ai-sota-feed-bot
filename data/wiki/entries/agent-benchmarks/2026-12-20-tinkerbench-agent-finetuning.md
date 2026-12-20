---
title: "TinkerBench scores agents on the quality-cost frontier after fine-tuning"
date: 2026-12-20
theme: domain-suites
evidence: [ba9c2437b640f353]
---
TinkerBench-AA tests whether an agent can choose a small base model and fine-tune it for a specialized task, then scores how much the result expands the quality-cost Pareto frontier. The suite has 20 tasks, including 10 held out, and gives each run $250 of training compute. At launch, GPT-6.3 Astra led with 30.5; the benchmark reports its fine-tuned models averaged about 25x lower inference cost and 25 points higher quality than the untrained starting models. This measures training and model selection as agent capabilities, rather than grading code output alone. Results come from the benchmark's launch evaluation.
