---
title: "Sandbox benchmark: startup is rarely the bottleneck, file I/O over virtiofs is"
date: 2026-12-29
theme: local-sandboxes
evidence: [f324ea8748838ebf]
---
AgentConnect benchmarked bubblewrap, runc, gVisor, Firecracker, Cloud Hypervisor, microsandbox and Kata on one 16-vCPU nested-virtualization machine (2 vCPUs and 2 GiB per sandbox). Median create-run-destroy ranged from 0.043 s (bubblewrap) to 0.716 s (Firecracker); Kata took 3.4-5.9 s.

Unpacking 20,000 files took 2.58 s on a block device but 41.5 s over microsandbox's virtiofs, about 16x slower. gVisor was the only option with a clear syscall penalty (7.19 s vs 1.74 s on a 1M-call loop).

Self-published, with 2-3 samples per test (20 for startup) on one machine. Their advice for untrusted code that installs dependencies: a microVM with a guest-owned block device. Re-measure on your hardware.
