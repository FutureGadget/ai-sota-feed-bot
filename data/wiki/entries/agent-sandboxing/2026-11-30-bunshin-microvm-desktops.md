---
title: "Bunshin clones a running microVM to give each agent a Linux desktop in about 100 ms"
date: 2026-11-30
theme: local-sandboxes
evidence: [f1758fa7b31a006c]
also: [tool-use]
---
Bunshin is a KVM microVM engine in plain C that runs many sandboxed Linux desktops (a browser at 1280x800) on one ordinary machine. A new desktop starts in roughly a tenth of a second by copying a running one; agents drive it through MCP tools, and a local console lets a human watch and take over each session.

For builders: computer-use agents get VM isolation per task without a cloud sandbox bill, and snapshot-cloning removes boot time as a reason to reuse a dirty desktop. It is infrastructure only; you bring the agent and the policy.
