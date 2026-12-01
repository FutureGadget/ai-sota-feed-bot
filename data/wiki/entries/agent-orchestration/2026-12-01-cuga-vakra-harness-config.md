---
title: "Harness changes alone lift IBM's CUGA from 19% to 53% on VAKRA multihop with the same model"
date: 2026-12-01
theme: harness-choice
evidence: [167cc122864d48b1]
also: [agent-benchmarks]
---
IBM Research kept GPT-OSS-120B fixed and changed only CUGA's harness: tool selection, multi-step execution, and answer production. Multihop success rose from **19% to 52.8%**, and CUGA beat a LangGraph ReAct agent on the same model across all four VAKRA capabilities. The changes ship as reusable, open-source configuration options, not benchmark-specific code.

For builders: before paying for a bigger model, test harness settings. On this benchmark they were worth more than most model upgrades.
