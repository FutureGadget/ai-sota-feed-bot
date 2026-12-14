---
title: "Decision-model judges change 10-41% of answers when options are reordered; isolating recurrent state fixes it"
date: 2026-12-14
theme: trusting-the-judge
evidence: [dcfb034eb904daba]
---
Decision models return a probability per option in one forward pass, which is why they serve as cheap judges. On 600 multiple-choice questions, cyclic shifts of the options changed about 10% to 41% of the answers of 4 of 5 deployed models.

Rev, fine-tuned from Qwen3.5, scores each option on its own path through a shared prefix trie and restarts the recurrent layers per option (paper-reported):

- **Invariance:** 1 of 400 answers changed under reordering, against at least 126 to 189 with attention masking alone.
- **Cost:** about 7 times fewer forward FLOPs than one input per option for the 4B model.

Before trusting a single-pass judge, shuffle the options and count the flips. An accuracy measured at one ordering need not hold at another.
