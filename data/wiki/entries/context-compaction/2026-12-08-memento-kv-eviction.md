---
title: "Evicting KV entries by future accessibility keeps near-full accuracy at 12% of the cache"
date: 2026-12-08
theme: compressed-serving
evidence: [e081dcd6eb247248]
also: [agent-latency]
---
In multi-turn agent inference a KV-cache budget forces eviction before anyone knows which tokens a later turn will need. Existing policies score tokens by current-query attention, so a token that spikes once can outlive one that later queries would use repeatedly.

MEMENTO is training-free. The model rereads its memory context during decoding, and tokens are kept by how accessible they are to that reread. The reread is batched into the decoding pass at a stated cost of 1+ε forward passes per step.

With two 30B-scale reasoning models on BrowseComp-Plus, τ²-bench, and SWE-bench Verified it beat eviction baselines. One model nearly matched full-cache accuracy on two of the three suites with as little as 12% of the cache. Results are author-reported.
