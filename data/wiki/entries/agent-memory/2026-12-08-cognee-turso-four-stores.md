---
title: "Cognee runs all four memory stores on one embedded engine, with a file per dataset and listed limits"
date: 2026-12-08
theme: local-first-stores
evidence: [7561cb71995e5948]
also: [vector-kb]
---
Cognee's relational, graph, vector, and session-cache stores can now all run on Turso Database, the Rust rewrite of SQLite, as local files. Each dataset gets its own graph file and vector file, so isolation is the file boundary.

The limits are stated:

- Vector search is an exact cosine scan, with no ANN index.
- One process per set of files; a second raises an error naming the file.
- Remote URLs are a hard error, never a silent fallback.
- Writes default to WAL; an MVCC mode makes graph and vector writes concurrent, with retries.

Of ten engine problems found on pyturso 0.7.2, two were fixed on 0.8.3 and two still abort the process. Pin the engine version if you adopt it.
