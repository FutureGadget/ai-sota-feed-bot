---
title: "About 1 in 750 of the top million domains publishes anything that tells an agent what the site offers"
date: 2026-12-07
theme: discovery-and-definitions
evidence: [f3974462df947178]
also: [mcp]
---
ProbeLab surveyed the Tranco top 1 million domains for every agent-discovery mechanism catalogued by the IETF's DAWN effort, and counted only documents that pass validation.

- 1,340 domains (0.134%) had at least one hit. 558 publish an agent-only mechanism such as an A2A card or a DNS record. The other 782 publish only an `api-catalog` that links to an agent endpoint.
- Among the top 1,000 domains the rate is about 1 in 70. In the bottom half of the list it is about 1 in 950.
- In a random sample of 1 million long-tail domains it is about 1 in 3,500.

An agent cannot rely on site-published discovery today, so keep your own registry of endpoints.
