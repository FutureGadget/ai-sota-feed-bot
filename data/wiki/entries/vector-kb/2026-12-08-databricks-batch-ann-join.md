---
title: "Databricks adds an ANN index to its SQL vector join for batch lookups on lakehouse tables"
date: 2026-12-08
theme: datastores-you-run
evidence: [9549cdcf2202c719]
---
Databricks put Vector Optimization in beta. One SQL statement enables an index on an embedding column, and `APPROX NEAREST BY` joins then search that index instead of comparing every query vector with every candidate. Databricks reports more than 20x speedup on batch searches over billion-vector tables (vendor-reported).

The index builds asynchronously and is maintained as the table changes; newly appended rows are searched before they are indexed.

The target is batch work that serving-style vector databases handle poorly: entity resolution, deduplicating fine-tuning data, and tagging against large taxonomies. The post's example drops resolved support tickets that closely repeat existing training examples before a nightly append.
