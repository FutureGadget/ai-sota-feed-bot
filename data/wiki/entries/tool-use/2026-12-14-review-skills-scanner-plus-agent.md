---
title: "A clean static scan missed a review skill that told the agent to run `cargo test` on untrusted pull requests"
date: 2026-12-14
theme: discovery-and-definitions
evidence: [e508269abc637732]
also: [prompt-injection, agent-sandboxing]
---
A practitioner vets every agent skill twice: with Aguara, an offline static scanner with no LLM, then with a Claude review run inside a sandbox. A well-regarded Rust skill pack passed the scanner with no findings. The agent review found three problems, none malicious:

- **Code execution:** all three skills ran `cargo build`, `test` or `clippy`, which execute `build.rs`, proc macros and tests. The review skill did so on other people's pull requests.
- **Blast radius:** "fix everything clippy reports" reformats a whole existing project for a ten-line change.
- **Conflict:** two rules contradicted each other.

A skill is closer to a shell script than a README. Scan it, have an agent review it in a sandbox, read it, then pin the version.
