---
title: "One unauthenticated request to Milvus's management port disables auth for the whole cluster"
date: 2026-12-01
theme: datastores-you-run
evidence: [d5061255abe37077]
---
Remedio's disclosure shows a single unauthenticated request to Milvus's management port switches authentication off cluster-wide. From there an attacker controls every stored vector, document, and credential, and the researchers chain it to remote code execution.

For builders: a self-hosted vector store holds the retrieval corpus agents trust, so its management plane is part of the agent's attack surface. Keep management ports off any reachable network, patch to the fixed release, and treat the store's contents as compromised if the port was ever exposed.
