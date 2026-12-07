---
title: "Decoy LiteLLM, Ollama and vLLM servers drew 426,832 requests in four weeks; some tried to swap the model"
date: 2026-12-07
theme: egress-and-escapes
evidence: [a589910bee441a57]
also: [prompt-injection]
---
Vectoral ran decoy inference servers that looked misconfigured for open access. In four weeks they logged 426,832 requests from 11,312 IPs. The first malicious request arrived within 5 hours.

- About three quarters was inventory: model lists, version and health checks. Only about 6% of addresses asked for a generation.
- 7.5% of requests hunted for secrets such as `.env` and cloud credentials.
- 2,161 requests probed for internal MCP servers.
- Unauthenticated Ollama management routes were used to try reading `/etc/shadow` and to scan the internal network.

The authors rate one attack as new: replacing the model being served. Whoever controls the responses can alter tool calls and reach the client machines.

Keep inference and model-management routes behind authentication.
