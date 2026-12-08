---
title: "Ten coding agents save pasted secrets to local history unredacted; only Windsurf encrypts it"
date: 2026-12-08
theme: credential-boundary
evidence: [5fa5ce45e547e300]
---
An audit of how ten AI coding tools store chat history on disk (Claude Code, Codex CLI, Cursor, Gemini CLI, Windsurf, Cline, Aider, OpenCode, Continue, Goose) found none strip secrets before saving. A pasted `.env` or a key printed by a command is written as-is. Only Windsurf encrypts local history; the author is also promoting a scanner for these files.

- The files sit outside git in home-directory folders, so Gitleaks and TruffleHog never see them.
- Most tools keep them with no expiry.
- Deleting a chat can leave the secret: Continue keeps a separate always-on log, and SQLite-backed tools (Cursor, Goose, OpenCode, Codex) leave deleted text in the file until it is compacted.

Treat a pasted credential as leaked to local disk and rotate it.
