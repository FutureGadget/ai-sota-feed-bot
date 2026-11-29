---
title: "pg_pinecone adds filter-during-search vector indexes to existing pgvector columns"
date: 2026-11-29
theme: datastores-you-run
evidence: [be8b80fc934e7f93]
also: [grounding]
---
Pinecone released pg_pinecone, an Apache-2.0 Postgres extension that indexes existing pgvector columns without a Pinecone account. Its native engine uses IVF clustering with RaBitQ compression (about one bit per dimension) and applies the filter during search, choosing a strategy by selectivity. Post-filtered HNSW can return too few rows for narrow filters such as one tenant.

Vendor-reported: with 10% of rows matching, it reached **1.000 recall in 12.3 ms** against 0.920 at best for HNSW with iterative scans (5.9 ms). On one million 768-dimension vectors the index was **136 MB**, against 2 GB for half-precision HNSW. An optional remote engine offloads search to Pinecone without SQL changes.

For builders: multi-tenant RAG on Postgres no longer forces a choice between filters and recall. Benchmark it on your own tenant-size skew.
