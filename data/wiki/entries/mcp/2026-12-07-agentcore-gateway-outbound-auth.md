---
title: "AgentCore Gateway signs outbound calls for three auth models behind one MCP endpoint; the agent holds no key"
date: 2026-12-07
theme: auth-and-governance
evidence: [cae403aa88f4b43a]
also: [agent-sandboxing]
---
AWS describes using Bedrock AgentCore Gateway as the single MCP endpoint in front of backends with different auth. The gateway stores credentials, refreshes tokens, and signs each outbound request. The agent never touches a credential, and a token expiring mid-task no longer stops the run.

Three strategies sit behind the one endpoint:

- **User OAuth (authorization code):** the agent pauses until the user consents in a browser.
- **Machine-to-machine OAuth (client credentials).**
- **IAM role-based signing.**

One operational catch: the user-consent flow needs MCP protocol version 2025-11-25, which adds URL-mode elicitation to hand the authorization URL to the client. Changing the version after targets are registered means recreating the gateway and re-registering them.

Vendor walkthrough, no measurements.
