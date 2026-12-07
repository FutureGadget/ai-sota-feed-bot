---
title: "Separate instruction fields cut override attacks on a guard model; a fake verdict still flips 14-17%"
date: 2026-12-07
theme: model-defenses
evidence: [7473a85331fa31e3]
also: [llm-as-judge]
---
An evaluation of Jev 1.13.0, a commercial decision model that takes instructions in a field separate from the content it scores, against Llama Guard 4 and Qwen3Guard-Gen-8B.

- Without task-specific fine-tuning it scored about 9 F1 points above Llama Guard 4 on English harm classification, and 1.0 (prompts) and 6.1 (responses) points below Qwen3Guard strict.
- A cascade that sends about one fifth of prompts to Qwen3Guard strict beat Qwen3Guard alone by 1.8 F1 points. The response cascade showed no such gain.
- At the default threshold with MLCommons category names it flagged 63.7% of benign OR-Bench-Hard-1K prompts.

Separating fields reduced instruction-override and question-hijack attacks. A fake verdict in the content still flipped 14.0% of correct harmful-prompt decisions and 17.3% of harmful-response decisions.
