---
title: "Models misread omitted and null fields in stateful tool calls; accuracy falls 76% to 50% when the rule flips"
date: 2026-12-01
theme: calling-reliability
evidence: [ee795dab51683561]
---
A benchmark on how LLMs treat omitted, null, and default-valued fields in stateful tool calls finds accuracy drops from **76.2% to 49.5%** when the convention for what an omission means is reversed. Models carry a prior about absence ("missing means unchanged") rather than reading the tool's stated rule.

For builders: PATCH-style update tools are a silent failure point. Make absence explicit in the schema, for example a required field or an explicit `clear` value, instead of relying on the model to honor a documented convention.
