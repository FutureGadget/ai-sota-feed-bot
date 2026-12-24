---
title: "Single-agent information-flow control fails across agents; MASIF fixes it with shared taint"
date: 2026-12-24
theme: harness-controls
evidence: [edd8fa086ac54f88]
also: [multi-agent]
---
Single-agent IFC defenses such as FIDES and CaMeL break in multi-agent systems: an attack FIDES blocks inside one agent succeeds across two, because the data **loses its untrusted label** when passed between them. Treating every inter-agent message as untrusted blocks the attack but cripples legitimate collaboration.

MASIF keeps a global variable store (agents pass untrusted content as opaque references), global taint tracking with attribute-based access control, and a schema-enforcing boundary for untrusted agents. On the new Massette benchmark (AgentDojo extended, injections crossing up to four agent boundaries), three open-weight models fall to at most 0.6% attack success, and 0% with a per-tool argument rule. Paper-reported.

For builders: carry taint labels across agent handoffs, not just inside one agent.
