---
title: "Pre-registered skill benchmark: a one-sentence persona gets about three quarters of a skill pack's gain"
date: 2026-12-10
theme: harness-effects
evidence: [bc273e8f59c518bb]
also: [agent-evaluation]
---
**SeniorBench** pre-registered its test of the SeniorGate skill pack: 63 held-out tasks, 3 runs each, 5 conditions.

- **Skill vs none:** +7.9 points on Claude Sonnet 5.5, mostly from one behavior: runs that wrote the implied regression test rose from 50% to 97%.
- **Persona control:** one sentence ("You are a senior backend engineer...") scored +5.8 points and matched the 97%.
- **Gates:** removing the pack's gates changed nothing measurable (+0.3 points) while they nearly doubled wall-clock.
- **Competing pack:** its skills were invoked in 5 of 189 runs and scored like no skill.
- **Cost:** 1.7-1.9x a no-skill run.

The author had seen the criterion names, so gains are an upper bound. For builders: benchmark a skill against a one-line prompt and check it is invoked at all.
