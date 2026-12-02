---
title: "Sandprobe grades what a hijacked agent can reach from inside its sandbox, passing a check only on proof"
date: 2026-12-02
theme: egress-and-escapes
evidence: [eea8135d9d9f7604]
---
**Sandprobe** (MIT, v0.x) runs a read-only probe inside the sandbox as the agent and in about a minute checks four classes: readable secrets (env, other processes, credential files, cloud metadata), ways out (DNS, HTTPS, other ports, proxies), persistence that survives a reset, and amplifiers (sudo, setuid, Docker sockets, the Kubernetes API).

A check passes only on a negative proof, such as a refusal next to an allowed twin; a silent failure is "unknown", not a pass. It supports local Docker, Kubernetes, E2B, Daytona, Vercel, Cloudflare, and others, and exits non-zero for CI. Its only published results are demo boxes: vulnerable 1/6, hardened 6/6.

For builders: run it in CI and use `compare` to catch a regressed box, such as a re-committed `.env`.
