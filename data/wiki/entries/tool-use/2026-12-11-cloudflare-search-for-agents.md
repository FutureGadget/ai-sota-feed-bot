---
title: "Cloudflare serves a per-site search endpoint at /.well-known/search that returns passages, not answers"
date: 2026-12-11
theme: agent-native-surfaces
evidence: [21e310ee50c7ec90]
also: [grounding]
---
**Search for Agents** indexes a zone with AI Search and answers queries on the site's own domain, so an agent queries a site instead of crawling it. In beta on all plans (via InfoQ).

- **Output:** up to 10 Markdown chunks above a 0.4 match threshold, with relevance scores. No generated answer, since the caller has its own model.
- **Discovery:** `agent:` metadata injected into each page's head names the endpoint and method.
- **Methods:** GET, or HTTP QUERY with the search in the request body.
- **Defaults:** 1,024-token chunks with 10% overlap, a 24-hour sync, subdomains excluded.

The zone's bot management, AI Crawl Control and WAF rules still decide which agents may search.

For agent builders: check a site for the metadata before fetching its pages.
