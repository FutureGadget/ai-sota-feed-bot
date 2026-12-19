---
title: "SageMaker ranks inference layouts by cost after they meet a numeric SLO"
date: 2026-12-20
theme: caching-and-serving
evidence: [66fb6d5229406270]
---
SageMaker AI inference recommendations now accept numeric targets for p50 or p90 latency, deployment throughput, or cost per million output tokens. It benchmarks candidate instance and tensor-parallel layouts on real endpoints, marks each MET or NOT_MET, and ranks qualifying layouts by cost. This makes the production SLO part of the configuration search instead of optimizing for a direction and checking later. AWS says these benchmark jobs incur standard endpoint charges.
