---
title: "OpenAI's agent authorization design issues per-request grants from each service, not a shared service account"
date: 2026-12-18
theme: agent-authorization
evidence: [67ca65acbc3b1194]
also: [agent-sandboxing]
---
At QCon AI NY, OpenAI's Nancy Wang argued that both common grants fail for agents. A reusable service account leaks broadly. Borrowing the engineer's own access fails quietly: the agent truthfully reports "all patched" after seeing only the services it could read.

- The system records an investigation; a coordinator asks each affected service through that service's own worker.
- **Each service issues the grant** (for example, read one deployment record for this investigation until 17:00). Delegation can only narrow it.
- **Revocation needs a live check:** a service that validates a signed token locally still allows a read after cancellation.
- **Credentials stay out of the model's context:** a supervisor on the sandbox's egress path attaches them.

Grants also tie each logged read to who asked.
