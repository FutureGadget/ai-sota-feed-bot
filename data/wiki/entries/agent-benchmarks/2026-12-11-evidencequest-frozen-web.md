---
title: "Live search endpoints degraded five of ten benchmark runs and cost one model up to 15 points"
date: 2026-12-11
theme: trusting-the-score
evidence: [3e37dd7dd2b182c7]
---
**EvidenceQuest** is 120 Brazilian Portuguese web-agent tasks built to remove three sources of score noise:

- **Fact recall:** tasks are filtered with closed-book probes; thirteen models without tools solved 2.7% of attempts.
- **Lenient grading:** a typed, deterministic grader scores numeric answers with no LLM judge, agreeing with human review on 99.0% of 300 audited answers.
- **The live web:** a frozen snapshot serves all tools offline, so runs replay exactly.

Local and live scores correlate at r=0.99, yet live search was degraded in five of ten live runs. In eleven of thirteen model pairs, the reasoning variant's larger generation budget lowered accuracy (author-reported, 26 models).

For builders: freeze the tool backend before comparing agents on web tasks.
