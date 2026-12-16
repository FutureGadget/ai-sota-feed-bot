---
title: "Correcting a judge-reported 34% attack success rate for judge error gives 27%, with a far wider interval"
date: 2026-12-16
theme: correcting-judge-error
evidence: [9502a1c5c1d0802c]
also: [agent-evaluation]
---
Evaluations usually report an LLM judge's raw pass rate with a confidence interval that treats the judge as error-free. The paper restates the standard correction and shows what it does to real results.

- **Worked example:** the correction moves a result across a deployment threshold and widens the interval nearly sixfold.
- **JailbreakBench:** the judge-reported 34.0% attack success rate for GPT-4 corrects to 27.0% (95% CI 15.1% to 39.0%).
- **Survey:** most of seven published judge-based evaluations omit the per-class judge error rates the correction needs.

The authors propose a six-element minimum reporting standard. For a release gate, record the judge's false-positive and false-negative rates on labelled data, not only its agreement rate.
