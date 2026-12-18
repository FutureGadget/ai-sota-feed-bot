---
title: "Agents stop on visible tool errors but answer 34% of the time from plausible wrong results, mostly wrong"
date: 2026-12-18
theme: tool-failures
evidence: [72562b934ef004f4]
also: [agent-reliability]
---
A preprint ran 150 HotpotQA questions through a search tool under six failure conditions, across eight model configurations (7,199 episodes).

- **Visible failures are handled:** only 1.2% answered after an error and 1.8% after an empty result.
- **Plausible failures are not:** with the gold evidence removed but normal-looking paragraphs returned, agents answered in **33.9%** of episodes, and 78% of those answers were wrong.
- **Size did not help** (Qwen 3.5 2B to 9B). Thinking did: it cut those failures from 52.0% to 12.7% on 9B.
- **Cross-checking beats self-checking:** 27.7% vs 8.5% recall with thinking on. A rule check plus a cross-check caught 84.7%, but flagged 15% of correct answers.

Test tools that return confident wrong data, not only tools that fail loudly.
