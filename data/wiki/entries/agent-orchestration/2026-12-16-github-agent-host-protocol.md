---
title: "GitHub's Agent Host Protocol moves the agent session out of the editor and into a host"
date: 2026-12-16
theme: runtime-substrate
evidence: [d96055b8d0cf4e72]
also: [tool-use]
---
GitHub published the Agent Host Protocol (AHP), an open protocol that separates an agent session from the client showing it. An agent bundled in a VS Code extension stopped when the window closed; under AHP the host owns the session and any client attaches.

- **Channels:** root, session and chat are required. Terminals, MCP additions and OpenTelemetry reporting are optional.
- **State:** clients send ordered actions; the host is the authority and broadcasts updates. After a network drop, clients replay queued actions and the host reconciles.
- **Two hosts:** VS Code's in TypeScript and a cloud host in Rust. Comparing them exposed gaps such as shell output with no PTY.

One session can start in an app, take an approval on a phone and finish as a cloud pull request.
