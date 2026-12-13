---
title: "Oxide's self-hosting pattern: an orchestrator VM that creates a fresh VM for each agent session"
date: 2026-12-13
theme: managed-platforms
evidence: [9ad587a328a88c23]
---
An agent harness is a CPU process that calls an LLM over the network and runs tool calls locally, so it is hosted apart from GPU inference. Oxide argues for virtual machines over containers for that process: agents need strong isolation to avoid deleting data or interfering with each other.

The pattern: run the orchestrator as a VM that creates a fresh ephemeral VM for each agent session. It fits agents that behave like long-lived services and agents that behave like bounded CI/CD jobs.

Oxide demonstrates it with Claude Code self-hosted environments and Amp self-hosted orbs on its own hardware (vendor post). It notes Claude Code's self-hosted documentation steers readers toward containers without explaining the VM route.
