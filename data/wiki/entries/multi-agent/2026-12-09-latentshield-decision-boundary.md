---
title: "LatentShield monitors latent agent-to-agent messages at decision nodes without decoding them"
date: 2026-12-09
theme: oversight-and-safety
evidence: [038b2d7411dc1d48]
also: [prompt-injection]
---
When agents exchange hidden states instead of text, text monitors have nothing to read. LatentShield limits the blast radius and adds a checkpoint:

- **Units:** the workflow is split into Multi-Agent Decision Units. Agents talk in latent space inside a unit; only tokens cross unit boundaries.
- **Monitor:** before a unit's decision node writes its output, a trained readout pools the latent trajectory and maps it into a frozen Llama Guard, with no decoding to text. Above a threshold, a safety instruction is added.

On Qwen3-4B it cuts mean failure rate 36.2% relative to unguarded LatentMAS, and a monitor trained on one unit shape transfers to unseen sizes and graphs.

Latent communication is still research; the design point is keeping token-space boundaries you can audit.
