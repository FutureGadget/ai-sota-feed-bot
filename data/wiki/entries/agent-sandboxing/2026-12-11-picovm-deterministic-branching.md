---
title: "PicoVMs cold-start agent sandboxes in 1.58 ms and rebuild any past state from an event journal"
date: 2026-12-11
theme: managed-platforms
evidence: [ef5aeb167e6262c6]
also: [scalability]
---
Branching and reproducing agent environments is costly when state is scattered across virtual devices. **Picobox** (open source, 8.5k lines of kernel and VMM) runs unmodified Linux container images as deterministic state machines:

- **Deviceless:** hypercalls replace virtual hardware, so all external events cross one boundary.
- **Self-contained state:** everything lives in guest memory, and a host fork branches an environment copy-on-write.
- **Deterministic:** a compact journal of external events rebuilds any past state.

Against Kata Containers on Firecracker (author-reported): 1.58 ms cold start, tasks 1.34x faster, 178x more idle environments, branching up to 314x faster. It replayed reference solutions for 98.7% of 1,067 tasks from six agent benchmarks identically.

For builders: deterministic replay turns sandbox state into a debugging and eval artifact.
