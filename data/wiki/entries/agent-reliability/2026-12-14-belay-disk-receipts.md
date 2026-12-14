---
title: "Belay records what a coding agent changes on disk per tool call, flagging 110 of 110 test-tampering runs"
date: 2026-12-14
theme: merge-gates
evidence: [b6cb4688508c45ea]
also: [agent-observability]
---
Belay is an Apache-2.0 recorder that prints one line after every tool call that changed a file and keeps the full record as a receipt. It reads the disk, not the agent's summary.

- **Replay (author-reported):** over 2,115 published EvilGenie runs it flagged 110 of 110 counted runs that changed a protected test file and 0 of 1,704 clean runs. The check is not independent: the benchmark's scorer hashes the same files.
- **Why a diff is not enough:** a script can edit a test, run it and restore it with `git checkout`, leaving `git diff` empty.
- **Limits:** no undo, no record of reads or network calls, and it missed two runs that deleted a test file.

Use it as evidence beside the final message, not as a sandbox.
