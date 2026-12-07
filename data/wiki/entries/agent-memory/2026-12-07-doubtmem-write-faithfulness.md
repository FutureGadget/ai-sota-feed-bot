---
title: "Rewarding each memory write for faithfulness, not the final answer, targets hallucinated entries at extraction"
date: 2026-12-07
theme: memory-integrity
evidence: [1efb4d30f7a130d8]
---
Memory agents trained with RL are usually rewarded on final QA accuracy. A fabricated memory that happens to support a right answer earns the same reward as a faithful one, so extraction errors go unsupervised. Typical errors: inventing an unstated fact, or storing an assistant suggestion as a user preference.

DoubtMem supervises each memory operation where it is taken. The policy checks the source and grounding of a candidate before writing, and each operation type is optimized on its own faithfulness axis, with no downstream QA in the training signal.

On HaluMem the authors report 68.00% QA accuracy with an 11.83% hallucination rate.

For builders without a training loop the transferable part is the check: verify who said a fact, and where, before it enters the bank.
