---
title: "CommunityKV selects a sparse KV budget through token communities"
date: 2026-12-20
theme: kv-state
evidence: [b90d5c943ecd4015]
---
Amazon's CommunityKV builds a token-attention graph during prefill, groups keys with Leiden community detection, then scores community centroids to choose a fixed token budget for exact attention. Shared graphs reduce metadata overhead from as much as 82% of the KV cache to about 15%. On LongBench v2, Qwen3-8B scored 31.1% with a 4,096-token budget versus 31.4% for full attention; generating 32K tokens from a 131K context was 1.55-1.71x faster, with graph construction adding about 7% to prefill. Long generations can drift between communities, so the method needs workload-specific quality checks and periodic repartitioning.
