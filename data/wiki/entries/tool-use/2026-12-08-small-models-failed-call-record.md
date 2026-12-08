---
title: "How small local models react to a failed tool call follows model family, not size"
date: 2026-12-08
theme: calling-reliability
evidence: [141348233962bed3]
also: [agent-reliability]
---
Harnesses keep a failed call and its error in context. A study of 15 local open-weight models (0.36B-8B) over 8,593 graded episodes measured what that does.

- Exact repeats of a call that should not be resent ranged from 0% to 70%. At about 1.7B, SmolLM2 repeated 38% and Qwen 0%.
- Invalid-argument calls made up 87% of those repeats.
- Models that rarely repeated quit: only 22.4% of temporary outages were retried.
- Removing the failed call cut pooled repetition 5.0 points but raised Llama 3.1 8B from 21% to 61%.
- Replacing the error text with a generic message cut success 9.6 points.
- A no-repeat instruction and a loop guard did not change success.

Keep the specific error text, and test failure handling per model.
