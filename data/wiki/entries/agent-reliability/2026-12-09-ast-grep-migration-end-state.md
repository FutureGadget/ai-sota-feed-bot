---
title: "Agents stop migrations at green tests with 5-25% of old call sites left; lint rules define the end state"
date: 2026-12-09
theme: deterministic-boundaries
evidence: [fa5e272eb15ea456]
---
A practitioner report from 212 benchmark runs of agent-driven code migrations: agents stop once their check command passes, even when 5% to 25% of old call sites remain.

The working setup:

- **Rules:** ban the old pattern with ast-grep rules in CI and keep a shrinking ignore list, so every unmigrated file is tracked. About a hundred rules fail CI in under a second.
- **Throwaway skill:** keep migration steps in a temporary skill and delete it in the PR that empties the ignore list.
- **Protect the rules:** put rule files under CODEOWNERS so an agent cannot weaken a check unnoticed.

One caveat: agents migrate the slop too. A silent `.catch(() => [])` is preserved in the new syntax unless someone reviews the logic.
