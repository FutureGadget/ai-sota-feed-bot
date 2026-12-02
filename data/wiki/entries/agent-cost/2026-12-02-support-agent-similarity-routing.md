---
title: "Similarity-based routing sends 47% of support tickets to a 40x cheaper model and cuts spend 45%"
date: 2026-12-02
theme: routing
evidence: [85c5516173505dae]
---
Weflayr routed one customer's support agent (14,823 tickets a month, 3-5 LLM calls each) between Claude Opus 5.5 and GPT-6 Luna. For each request, it finds similar requests in a benchmark of that workload and estimates each model's quality from them, then picks the cheapest model expected to match Opus.

AI judges compared every response with Opus's on understanding, accuracy, action relevance, and policy compliance. Vendor-reported estimates: cost per ticket fell from **$0.46 to $0.25** (45.4%), with **99% of requests same or better** and 1% worse.

For builders: the router is only as good as a workload-specific benchmark. Gate the routing on judged parity with your current model, not on a public leaderboard.
