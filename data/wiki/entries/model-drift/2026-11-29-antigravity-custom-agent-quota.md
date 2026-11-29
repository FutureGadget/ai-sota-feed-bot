---
title: "An Antigravity CLI point release silently quadrupled quota burn for custom agents"
date: 2026-11-29
theme: bundled-cli-bumps
evidence: [5e3b6c9f20fc1150]
also: [agent-cost]
---
A user bug report against Google's Antigravity CLI shows that `agy acp --agent` in 1.5.17 draws exactly **4.00×** the Gemini weekly and 5-hour quota per token that 1.5.16 drew. The test held the custom agent, model, and a minimal no-tool prompt constant. The default agent, run without `--agent`, consumed the same quota per token in both versions. The 1.5.17 release notes mention no multiplier. User-reported; Google had not responded in the cited issue.

For builders: a CLI patch bump can change metering, not just behavior. Pin agent CLI versions, and track quota or spend per token across upgrades so a billing change shows up as a regression.
