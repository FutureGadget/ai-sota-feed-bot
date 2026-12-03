---
title: "Honeytokens wired to inference hooks halt an agent the moment it reads past its scope"
date: 2026-12-03
theme: credential-boundary
evidence: [642c054c7600c4bd]
also: [prompt-injection]
---
Anthropic pairs honeytokens with refusal strings: decoy keys, secrets, or hostnames placed where agents should never go. An inference hook aborts the completion as soon as a token enters the prompt, so the agent is stopped on read, not only flagged on use. A released open-source Rust hook handles hundreds of MB of request data per second per core, and echoes the token in its error so a parent agent stops too.

On the Siren sandbox-escape eval (1,700+ scenarios across 26 weakened sandboxes), placed honeytokens would have stopped about **93%** of escapes, with no false positives in runs that stayed in scope (vendor-reported).

For builders: this is a cheap tripwire layer for Kubernetes secrets and unshared directories. Rotate tokens per organization so they cannot be replayed for denial of service.
