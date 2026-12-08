---
title: "AWS API Portal inventories MCP, A2A, and LLM endpoints from traffic logs and flags unprotected ones"
date: 2026-12-08
theme: auth-and-governance
evidence: [c5df12f40342e223]
also: [prompt-injection]
---
API Portal in Amazon API Gateway builds an organization-wide inventory of endpoints behind API Gateway, Application Load Balancer, and CloudFront, and labels which are MCP servers, A2A servers, or LLM endpoints. It reads AWS-side traffic logs and configuration, so nothing is installed or rerouted.

Each endpoint starts as a shadow API until a team promotes it. The portal then flags zombie and orphaned APIs and missing authentication, throttling, or WAF protection.

A companion AWS WAF rule group, AI Security, labels requests as LLM, MCP, or A2A, validates MCP and A2A messages against the protocol version in their headers, and can call Bedrock Guardrails. It runs in seven regions.

An undocumented public MCP server now shows up in the same audit as any other API.
