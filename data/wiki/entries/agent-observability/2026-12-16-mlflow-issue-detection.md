---
title: "MLflow Issue Detection clusters production trace failures and ranks them for a developer to triage"
date: 2026-12-16
theme: reading-traces
evidence: [46d723742f05168c]
also: [agent-evaluation]
---
Databricks introduced Issue Detection on MLflow. It runs on a schedule over new production traces, clusters related failures, merges duplicates, ranks issues by severity, suggests root causes and fixes, and monitors for regressions.

- **Target:** failures that golden eval sets miss, including ones behind an HTTP 200: response quality, user sentiment, token efficiency, tool-call retries.
- **Loop:** trace, detect, verify and fix, monitor. Detected patterns become new evaluation coverage.
- **Storage:** on Databricks, traces land in Unity Catalog Delta tables in the customer's cloud storage and are queryable with SQL.

The developer still decides which issues to act on. The post reports no precision or recall for the clustering, so review a sample of clusters before turning them into eval cases.
