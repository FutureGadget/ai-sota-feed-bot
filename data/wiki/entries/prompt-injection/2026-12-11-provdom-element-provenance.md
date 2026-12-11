---
title: "Tracking which script wrote each DOM element cuts forgery attacks on browser agents from 73-96% to 10.5%"
date: 2026-12-11
theme: harness-controls
evidence: [f18528fc92719dff]
---
Browsers discard which script origin created or edited each page element. That lets a third-party script rewrite first-party content an agent relies on, an attack the authors call **In-Page State Forgery**. **ProvDOM** instruments the browser runtime to record per-element edit history, invisibly to the page, and adds a task-conditioned relevance scorer that filters out content the task does not need before it reaches the agent.

On four attacks against WebArena-Verified shopping tasks, the strongest policy cut attack success from 72.7-96.4% undefended to at most 10.5%, with benign task success at 79.2% against 84.7% undefended (author-reported).

For builders: a DOM snapshot hides who wrote what. Ask whether an agent browser can tell first-party content from a third-party edit of it.
