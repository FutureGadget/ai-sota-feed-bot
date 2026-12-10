---
title: "CoSTA routes multi-turn assistants on conversation state, beating a production router by 16.7 accuracy points"
date: 2026-12-10
theme: routing
evidence: [53ade503cfb35a07]
---
The latest user message often hides how hard a turn is. **CoSTA** fine-tunes an open-weight router to pick one of four model tiers from the current message plus summaries of earlier turns and tool activity, prior tool names, and turn count.

- **Data:** 8,047 enterprise-assistant turns labelled by five-judge majority vote; 15 open-weight models fine-tuned with LoRA.
- **Context helps:** conversation context beat latest-message-only input for 13 of 15 models.
- **Replay:** offline against two deployed routers, CoSTA exceeded the untuned production router's tier accuracy by 16.7 points at lower estimated cost.

The paper also releases a 6,000-example synthetic benchmark and three fine-tuned routers.

For builders: feed the router tool history and turn count, not just the last message. Results are offline replay, not live traffic.
