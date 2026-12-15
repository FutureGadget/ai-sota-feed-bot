---
title: "A check-then-continue seccomp supervisor let 25% of racing connections through; SBX decides on its own copy"
date: 2026-12-15
theme: local-sandboxes
evidence: [d8ad2eae246e7a25]
---
SBX is an unprivileged Linux process sandbox for agents that run generated code and save scripts as skills. It combines Landlock and seccomp with staged writes and proxy-side credential injection.

The hard part is a TOCTOU race in seccomp user notification: after the supervisor checks pointer arguments and lets the syscall continue, the kernel may reread memory the attacker changed. SBX decides on a supervisor-owned copy and performs network calls and file opens on the worker's behalf.

- **Check-then-continue baseline:** 25,108 of 100,000 racing connections reached forbidden destinations, and 2,237 of 9,000 racing execs ran forbidden arguments.
- **SBX:** blocked every tested thread-based attack.
- **Startup:** median 1.62 ms against 191 ms for a Docker container.

Ask how any seccomp-notify sandbox closes this race.
