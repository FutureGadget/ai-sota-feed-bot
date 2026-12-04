---
title: "Swarms match single-agent accuracy on ProgramBench and SWE-sweep; the gain is speed"
date: 2026-12-04
theme: when-it-pays
evidence: [8d49955877b52d3e, b2015bc3031f84ac]
---
Ofir Press notes that Anthropic's recent system cards show multi-agent swarms matching, not beating, single agents on ProgramBench while finishing faster. He reports reproducing that on SWE-sweep, where Jeremy Ma's mini-swarm baseline matches a sequentially run single agent and uses fewer tokens.

The evidence is two posts, not a paper, and they give no numbers.

For builders: this agrees with the compute-matched studies already filed here. Buy a swarm for wall-clock time. Benchmark it against one agent run sequentially on the same tasks before you claim a quality gain.
