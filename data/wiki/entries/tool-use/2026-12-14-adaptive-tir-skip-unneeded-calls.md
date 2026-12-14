---
title: "A linear probe on a frozen 8B model routes 19.5-95.4% of queries away from tools without losing accuracy"
date: 2026-12-14
theme: guarding-the-call
evidence: [e7f1982e12b85e57]
also: [agent-cost]
---
Adaptive-TIR treats "should I call a tool" as routing. A linear probe on the hidden state of the last input token estimates whether the model already knows the answer. High scores skip tools, low scores use them, and the uncertain band writes a draft of at most 80 tokens whose entropy settles the choice.

Across two 8B models, eight QA and math datasets, and retrieval and Python tools (paper-reported):

- **Calls:** 19.5-95.4% fewer queries sent to the tool path, matching or beating always-on tool accuracy in 13 of 16 settings.
- **Harm:** tool calls that flipped a correct answer to wrong fell from 16.6% to 6.6%.
- **Latency:** up to 31% lower (estimated).

It needs hidden-state access, so it applies to self-hosted models.
