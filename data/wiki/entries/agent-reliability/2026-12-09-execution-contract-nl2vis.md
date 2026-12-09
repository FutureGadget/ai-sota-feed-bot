---
title: "Returning code only after it runs fixes delivery, not correctness"
date: 2026-12-09
theme: verifying-the-work
evidence: [c92b0c59233f757c]
---
A multi-agent chart-code pipeline treats execution as a delivery contract: each worker's code passes a four-gate harness with typed repair before anything is returned. Against a stock coding agent on the same model, sandbox and limits, it delivered an executed program on the first run for 135 of 150 VisEval items versus 14, with 1.16 mean executions versus 3.06.

Chart legality was tied, 82/150 against 81/150.

The authors state the limit plainly: execution verification guarantees a chart is produced, not that it is the right chart. A run-it gate cuts retries and non-shippable output; it needs a second check on the rendered result before it says anything about correctness.
