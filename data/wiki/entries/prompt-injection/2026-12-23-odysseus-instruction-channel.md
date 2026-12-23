---
title: "Odysseus flaws show a local-first agent mixes user instructions with untrusted content"
date: 2026-12-23
theme: injection-paths
evidence: [340449fcf9e01bfd]
---
Endor Labs found two vulnerabilities in PewDiePie's open-source Odysseus assistant, which reads email, manages the calendar and works with files on the user's machine, including scheduled morning "check-ins". The report traces the problem to how Odysseus passes instructions to the model: the user's instructions and untrusted data share a channel.

For builders: running locally keeps data on your hardware but does not separate it from instructions. Scheduled, unattended runs raise the risk because nobody sees the injected text.
