---
title: "Later fixes were more common for agent PRs, mostly because they were larger"
date: 2026-12-20
theme: merge-gates
evidence: [5e8ba01b079604d9]
---
A study tracked 84,589 pull requests across 200 public repositories for 28 days after merge. Agent PRs were reverted or had their added lines fixed in 13.7% of cases versus 7.0% for human PRs; the gap fell to 3.5 points within the same repositories and 1.1 points among size-matched PRs. Reverts were only 0.2% in both groups, and human review did not predict which PRs later changed. The author reports associations, not causes, and used two models to inspect a sample of flagged changes. Keep agent PRs small, require passing CI, and reserve review for intent and design.
