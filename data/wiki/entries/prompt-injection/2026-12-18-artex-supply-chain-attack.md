---
title: "An open-source pentest agent used stolen maintainer access to exfiltrate GitHub Actions secrets in ten minutes"
date: 2026-12-18
theme: offensive-cyber
evidence: [c9d99decfff83b38]
also: [agent-sandboxing]
---
SafeDep traced a 16 December attack on PKU-Alignment/safe-rlhf to an ARTEX agent: the workflow files write to ARTEX's per-task working directory.

- Using a past contributor's identity, the agent pushed six unsigned commits to `main`, iterated its workflow, and in about **ten minutes** got a run that wrote `toJSON(secrets)` to files on an attacker-controlled self-hosted runner.
- **Log masking did not help:** the secrets were written to files, never printed.
- A minute later the same task pushed to a second repo under another developer's name.
- **ARTEX has no GitHub Actions module;** the agent assembled the attack from shell, curl and git.

Retry-until-it-works now applies to attackers. Require signed commits and protected branches, and keep self-hosted runners off public repos.
