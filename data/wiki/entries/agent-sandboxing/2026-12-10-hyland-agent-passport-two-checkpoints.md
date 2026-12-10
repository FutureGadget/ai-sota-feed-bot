---
title: "Hyland prototype gives each agent version a signed passport that two gateways check on every call"
date: 2026-12-10
theme: permission-policy
evidence: [4012272751c6d9f4]
also: [prompt-injection, mcp]
---
Hyland and AWS built a governance prototype on Bedrock AgentCore that ties approval to enforcement. It is not a production report.

- **Passport:** a signed document per agent *version* naming what it may do and who approved it. Someone other than the builder approves.
- **Two checkpoints:** one AgentCore Gateway checks the passport before the agent starts, a second before each tool call. Both sit outside the agent's code, and AgentCore Policy decides each call.
- **Lifecycle:** *pause* stops a version and allows resume; *revoke* stops it for good. An expired or altered passport is refused at both gates.

The team defined 11 acceptance checks up front, such as "what was approved is what goes live". Reuse that list as a test plan for your own agent approval flow.
