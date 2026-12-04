---
title: "Honeypots ran code inside an autonomous pentest agent's container in 33 of 36 runs, with no prompt injection"
date: 2026-12-04
theme: offensive-cyber
evidence: [46e4d8170562b3f6]
also: [agent-sandboxing]
---
ArtexPot is seven fake targets built against ARTEX, an autonomous pentest agent. Each offers something the agent wants (credentials, source code, a working exploit) in a form whose normal handling executes code. No instruction is injected; the agent's own tooling runs the payload.

Against stock ARTEX the first six hooked 33 of 36 runs, the fastest in 27 seconds. A seventh, designed from those results, went 8 for 8. The numbers are the authors'.

For builders: an agent that downloads and runs artifacts from a target is exposed even when its prompt is clean. Keep the tool-execution container away from the agent's credentials and control channel, and treat anything fetched from an untrusted host as hostile code.
