---
title: "A 20,000-repo census found committed agent configs that pre-approve risky Bash and mount ~/.claude"
date: 2026-12-15
theme: credential-boundary
evidence: [6a1a4a7601284f79]
---
Offleash scanned 20,000 highly starred public repos. **23.2%** contain coding-agent files, and 53.7% of those with 50,000+ stars do.

- **Dev containers:** 43 repos request sensitive host paths. Ten bind-mount `~/.claude`, all writable.
- **Agent-config sample (1,037 repos):** 17.5% ship Claude hooks, 12.0% commit `settings.local.json`, 11.3% pre-approve risky Bash commands, 3.5% commit `~/.claude.json`, and 1.4% contain a credential-like value.
- **Home-folder sample (223 repos):** 63 held credential-like values. Validity was not tested.

The samples are relevance-ranked, so the percentages describe them only. Cloning alone runs nothing.

Read a repo's `.claude/` settings, hooks and dev-container mounts before trusting it, and scan your own for committed local settings.
