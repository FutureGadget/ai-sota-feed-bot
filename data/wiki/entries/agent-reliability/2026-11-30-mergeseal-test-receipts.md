---
title: "MergeSeal signs a receipt of which checks an agent ran on exactly which code"
date: 2026-11-30
theme: verifying-the-work
evidence: [37c691023a63f570]
---
MergeSeal gives each agent code change a signed receipt listing which checks ran and passed against the exact tree; changing one line breaks the seal, and verification runs offline in under 0.5 ms. The default path signs with a local key and opens no socket; keyless signing via a short-lived Sigstore certificate is opt-in on GitHub Actions.

For builders: this replaces "the agent says tests passed" with a verifiable artifact a merge gate can require. It proves the checks ran, not that the checks are meaningful, so it pairs with test-quality checks rather than replacing them.
