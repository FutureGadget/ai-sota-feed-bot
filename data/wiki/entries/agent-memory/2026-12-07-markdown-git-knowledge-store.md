---
title: "A Kafka copilot keeps its knowledge as markdown in git, with a closed list of relation types"
date: 2026-12-07
theme: local-first-stores
evidence: [f24a872bd16d2802]
also: [vector-kb]
---
Abundance AI stores its Kafka copilot's knowledge as markdown files in git, not in Postgres, MongoDB, or a graph database. The argument: git already gives a governed knowledge store its history, review, and rollback, and a database would mean rebuilding them.

Two rules keep the files manageable:

- **Relation types come from a closed list** such as `ownedBy`, `consumes`, and `supersedes`. The team says open vocabularies drift.
- **Text is the source of truth.** Any index or graph is derived and can be rebuilt.

The stated limit is scale: operational runbooks and a few thousand entities. Past that, a database earns its cost. The post cites Netflix's ontology-as-code practice as the same choice at larger scale.
