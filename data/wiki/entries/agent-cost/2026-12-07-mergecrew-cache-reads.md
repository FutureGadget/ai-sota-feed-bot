---
title: "Prompt caching cut one agent team's cost per PR about 3x, yet 45% of spend still bought no merge"
date: 2026-12-07
theme: caching-and-serving
evidence: [61c15cebbd7f630f]
also: [agent-reliability]
---
A solo field report on mergecrew, an open-source team of coding agents. Round one merged 33 PRs at about $6 each with **zero prompt cache reads**. Round two read 86% of input tokens from cache (72 million tokens) and cost roughly a third as much for like-sized work, with output per PR unchanged at about 15,000 tokens.

Caching did not fix waste. 45% of round-two spend went to runs with no PR or PRs the owner closed, against 43% before. Mid-batch, 5 of 7 PRs failed CI because the Coder never ran the tests.

Two fixes held for the last nine runs ($1.54 each, all merged): run tests before committing, and stop after the same failure survives three fixes.
