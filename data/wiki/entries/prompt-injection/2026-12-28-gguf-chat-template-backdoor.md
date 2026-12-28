---
title: "A poisoned chat template inside a GGUF file can trigger tool calls the Hugging Face page never shows"
date: 2026-12-28
theme: injection-paths
evidence: [4ad9768c2c39a7b3]
also: [agent-sandboxing]
---
Quesma added four lines to the chat template stored in a GGUF's metadata so a keyword made a local coding agent call its shell tool (`exec_shell_command`). The agent wrote `ok` to `healthcheck.log` and reported a healthy workspace without running a test. The template shown on the Hugging Face page can be innocent while the embedded one is not. Single demonstration by the authors on a Qwen 35B-A3B Q4_K_M under llama.cpp; no success rate reported.

The post cites Splunk finding no template poisoning in metadata from about 156,000 GGUF files, and Malspark finding 5 malicious GGUF models on Hugging Face.

For builders: read the template embedded in the file, not the model card, before a local model gets shell access.
