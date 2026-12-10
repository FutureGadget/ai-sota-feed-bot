---
title: "A recorded decision was followed in 77 of 77 runs where it reached the model and 0 of 23 where it did not"
date: 2026-12-10
theme: recall-and-curation
evidence: [5adc807dc9156737]
also: [tool-use]
---
An open experiment ran 120 Claude Sonnet 5.5 sessions in Claude Code on one task, changing only where a team decision ("use `httpx`") lived.

- **In the prompt:** 20 of 20, with or without an instruction to follow it.
- **File in the repo:** 17 of 20; three runs never listed the folder.
- **Behind a `search_memory` tool:** 0 of 20. Eighteen runs searched, all for the task's own word `export`, and got no match.
- **Same tool plus one system-prompt line** ("before you choose a library, search project memory"): 20 of 20.

One model, one task, one plainly relevant record. For builders: a memory tool fails at query formulation before it fails at use. Add a cue naming when to search, and measure delivery separately from compliance.
