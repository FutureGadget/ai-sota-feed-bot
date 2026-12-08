---
title: "Routing on billed cost, with one handoff after three strong-model steps, cuts spend about 42%"
date: 2026-12-08
theme: routing
evidence: [654d7cb149552632]
---
Relay-Router argues that routers tuned on list prices and single-turn benchmarks fail in agent workflows for three reasons: the hard part of a task shows only after the agent touches the environment, each mid-task model switch rewrites the prefix cache, and weaker models add steps and rework.

Its design prices those in. Offline, it models prefix-cache billing and usage inflation to pick model pairs by actual cost. At runtime a fine-tuned 4B router sends clear routine requests to the weak model. Everything else runs three steps on the strong model, then allows a single handoff.

Across three model pairs it stayed within 0.5 points of strong-model pass rates on average (2.1 at worst) and cut mean actual cost about 42%, up to 62%. Results are author-reported.
