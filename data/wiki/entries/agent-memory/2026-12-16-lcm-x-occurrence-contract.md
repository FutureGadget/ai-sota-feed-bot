---
title: "A memory plugin's losslessness needs a store audit against the host transcript, not a leaderboard row"
date: 2026-12-16
theme: measuring-memory
evidence: [d412c07a03debe4c]
---
A memory plugin does not own the transcript: the host replays, retries, merges and restarts it. The authors of LCM-X, a plugin for Hermes Agent, define an occurrence contract (every message occurrence is stored, a replay creates none) and audit the store against the host's transcript.

- **Found:** one shipped loss, a changed reply with no timestamp or message id was not stored. Retries and undos often left visible second copies.
- **Log check:** a stored match for each of 932 prompts per version.
- **Leaderboards do not cover this:** their published rows ran no compaction and no host ingest path, so they tested raw-message retrieval, not the plugin.

Audit a memory plugin under your host's retries before trusting its rank.
