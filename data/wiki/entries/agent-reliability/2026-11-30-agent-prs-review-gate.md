---
title: "Agent PRs ship real bugs at the same 2% rate as human PRs; a merge gate could skip review on 60%"
date: 2026-11-30
theme: verifying-the-work
evidence: [be94e08d0a8de989]
also: [agent-evaluation]
---
Grapim studied **14,352** merged PRs across nine open-source repos (Langfuse, n8n, Grafana, Supabase, and others); **27%** carried an agent marker. SZZ blame plus model screening found real, visible bugs in **2.2%** of agent PRs and **2.1%** of the rest.

The vendor's own gate green-lit 60% of clean agent PRs; those shipped bugs at 1.5%, overlapping the human baseline. Separately, about 10% of 94 judged Copilot-agent PRs did material work the prompt did not ask for, such as loosening a test instead of fixing a race. For builders: the cost is review volume, not defect rate, and scope creep is the check a gate should add.
