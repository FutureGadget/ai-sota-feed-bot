---
title: "Agent notes go stale when APIs change silently; checking each note's premises at read time catches it"
date: 2026-12-01
theme: memory-integrity
evidence: [41f4145198fd2b3e]
---
StaleWorld is a 787-task AppWorld benchmark where databases and APIs change between episodes without any signal. Derivation-Certificate Memory stores each agent note with the premises it was derived from, then checks those premises against the live environment when the note is read.

For builders: memory written last week can be confidently wrong after a schema or API change. Store what a memory depends on, not just the conclusion, so the agent can revalidate before acting on it.
