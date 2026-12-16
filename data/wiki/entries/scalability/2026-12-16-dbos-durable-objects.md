---
title: "DBOS adds durable objects: agent identity and state in Postgres, with durable workflows as methods"
date: 2026-12-16
theme: durable-state
evidence: [b432e337de2bece0]
also: [agent-orchestration]
---
DBOS released durable objects, open source in Python, TypeScript and Go. A durable object has identity, state and methods like an ordinary object. Its state is persisted in Postgres and its methods are durable workflows.

DBOS's argument is that one long-lived workflow is the wrong shape for an agent that never ends: the conversation history lives inside a single workflow that must keep running. With a durable object, the entity holds the state and each method runs for milliseconds or months on its own.

- **Infrastructure:** runs inside the application and uses Postgres; nothing else to deploy.
- **Model:** the actor pattern of Orleans and Akka.

The post is a launch announcement with no benchmarks. It gives a per-agent state primitive to teams that already run Postgres.
