---
title: "On AMD Radeon, vLLM's default attention backend can leave 60 of 64 compute units idle at 32K context"
date: 2026-12-16
theme: kv-state
evidence: [89da71c6a08ddd3d]
---
The vLLM team traced slow long-context decode on Radeon GPUs to the attention kernel, not memory. Serving Qwen3.8-27B-FP8 on two R9700 cards, one request with a 32,768-token history took **108.4 ms per token** with `ROCM_ATTN`.

- **Cause:** the unsplit kernel launches one work group per request and KV head. Two work groups keep at most 4 of 64 compute units busy and use 1.2% of measured memory bandwidth.
- **Fix:** `ROCM_SEGMENTED_ATTN` splits each KV head's history into 32 pieces and launches 64 work groups. Per-layer attention time falls from 4.37 ms to 0.099 ms.
- **Catch:** four of the six backends compared run only when you pass `--attention-backend`.

Numbers are for one model and vendor-measured. If long agent sessions decode slowly on Radeon, check which backend the server picked.
