---
title: "Trigger-activated image injection resists analysis: defenders recover the payload 6% of the time"
date: 2026-12-08
theme: injection-paths
evidence: [5bc191e2ef558032]
---
Dolos is an adversarial image carrying an obfuscated prompt injection aimed at one open model. It reads as benign until an attacker-chosen trigger phrase appears, then steers the agent into an action such as exfiltrating data. The authors report it is about as effective as earlier image attacks.

The change is on the analysis side. A defender who holds the image, knows it is malicious, and can query the targeted model recovered the payload in 6% of cases, against 77-81% for prior attacks. With the target model unknown, defenders mostly did no better than chance at picking it from seven candidates.

Incident response that depends on reading the injected text will not work here. Controls on what the agent may do after ingesting an image still apply.
