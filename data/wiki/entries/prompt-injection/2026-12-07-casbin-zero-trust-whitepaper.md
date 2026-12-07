---
title: "Apache Casbin's agent whitepaper: authorize every tool call outside the model, not once per session"
date: 2026-12-07
theme: agent-authorization
evidence: [836bc0ac8adc8162]
also: [agent-sandboxing]
---
The Apache Casbin community published a Zero Trust framework for agent authorization, built on NIST SP 800-207. It is a position paper with no measurements.

- **Verify every action, not every session.** A login or OAuth consent does not authorize the rest of the session. Each tool call, retrieval, and delegation is decided when it is made.
- **Assume the model is compromised.** System-prompt instructions are guidance. Enforcement runs in code the model cannot rewrite.
- **Grant least agency**, OWASP's extension of least privilege to what an agent may do.

The test it proposes: ask what the agent can do, for whom, and who decided. If the answer is "whatever its service account can do", that account is the blast radius of every injection and wrong guess.
