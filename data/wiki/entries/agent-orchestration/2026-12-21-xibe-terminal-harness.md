---
title: "Xibe reports a 47 ms terminal start and 21 MB idle footprint"
date: 2026-12-21
theme: harness-choice
evidence: [947c7019f85a8f0f]
---
The project describes Xibe as a terminal agent harness shipped as one C++26 static binary. Its README reports 47 ms to the first rendered prompt and 21 MB idle memory in an interleaved fresh-install test on an Intel i5-6200U with four threads and 16 GB RAM.

These figures cover startup and idle footprint. They do not compare task quality or end-to-end cost.
