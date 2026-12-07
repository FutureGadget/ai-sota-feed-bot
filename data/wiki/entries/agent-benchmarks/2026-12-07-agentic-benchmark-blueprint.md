---
title: "A benchmark-building guide puts stateful environments and rubric design, not task count, at the center"
date: 2026-12-07
theme: trusting-the-score
evidence: [ec19ed1cc9e83508, 7b7691b470ead858]
also: [agent-evaluation]
---
A methodology paper for building agent benchmarks, written from audits and benchmark-building experience. It reports no new scores.

It starts from flaws that audits keep finding: brittle or incomplete verifiers, exploitable harnesses, contamination, and missing statistical tests. It takes four positions. Tasks should carry real business value, be specified by domain experts, sit in the frontier difficulty band, and produce diagnostic output, not only a mean.

It names two engineering bottlenecks:

- **Stateful environments:** tool validity, state isolation, time invariance, security hardening.
- **Rubric design:** a four-axis taxonomy (evaluation surface, verification mechanism, scoring semantics, criterion origin), with human-judge pilots and control submissions as quality checks.

Useful as a checklist when you build an internal suite or review a vendor's.
