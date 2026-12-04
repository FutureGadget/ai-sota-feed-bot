---
title: "Cancelling a sandbox create after the backend accepts it leaks the container until expiry"
date: 2026-12-04
theme: managed-platforms
evidence: [abab8e642e88fffc]
also: [agent-benchmarks]
---
A controlled OpenSandbox Docker study ran 18 trials. All 12 normal destroys removed the container by the first check. All six creates cancelled after backend acceptance, but before the ID reached the client, kept their containers beyond 30 seconds. No caller held the ID, so no caller could delete them. Default-lifetime sandboxes were reclaimed by expiry at about 600 seconds; manual-lifetime ones needed an administrator.

The paper compares 15 execution components and notes that faster acquisition can come with more reserved capacity.

For builders: an agent timeout or a cancelled eval is not cleanup. Give every sandbox a finite lifetime, sweep for sandboxes no caller owns, and count leaked capacity in the cost of a run.
