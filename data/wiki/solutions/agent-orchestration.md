---
slug: agent-orchestration
kind: solution
title: "Design patterns for multi-agent systems and persistent agents"
question: "Which agent design pattern should I use?"
area: orchestration
status: active
obstacles: [multi-agent]
related_storylines: []
evidence: []
updated: 2026-12-31
themes:
  - key: code-driven
    title: Coordination written as code, not tool calls
    summary: Harnesses now drive sub-agent fan-out from programs, generated per task or written in plain JavaScript or Python, so coverage comes from control flow and one script can mix agents from different providers.
  - key: orchestrator-tooling
    title: Open-source orchestrators and multi-model routers
    summary: A wave of open-source and vendor orchestrators routes steps across models and makes sub-agent wiring visible; most are early, but they put the value in the routing and handoff layer, not the agents.
  - key: runtime-substrate
    title: The durable runtime underneath the agents
    summary: Workspace layout, durable queues, leases, and checkpoints are the load-bearing parts; options range from a Postgres recipe to purpose-built kernels and Google's Kubernetes-style AX.
  - key: harness-choice
    title: "Choosing a harness: frameworks, managed runtimes, portability"
    summary: Microsoft, LangChain, and OpenAI sell harnesses as managed runtimes, while evidence shows the best harness depends on model tier, with minimal harnesses winning on frontier models.
---

## TL;DR
Multi-agent patterns differ in one thing: who decides what runs next. It can be
one agent, your code, a checker, or the agents together. That choice sets the
cost, the speed and how the system fails. Start with one agent, let it spawn
workers when it needs help, and put a strict check on the result. For goals that
last days, save the state outside the agent and start it fresh.

## Patterns
**Start with one agent. When it needs help, give it a tool that spawns workers.**
A worker reads a lot in its own context and returns a short answer. Set three
limits first: workers cannot spawn workers, a cap on how many run at once, and a
token budget for the whole run.

**Change the pattern when you can name the problem.** Workers get skipped: move the
plan into code. Workers run for hours on separate parts: use a team with a shared
task board. Wrong answers get through: add a check.

**More tokens solve harder problems only when something can tell right from wrong.**
Against baselines with the same budget, multi-agent setups
[averaged 4.2 points lower](/topic/multi-agent#2026-11-16-matched-baselines-erase-multi-agent-gains).
With a strict checker, extra attempts add up: Google's parallel provers, checked by the Lean
compiler, solved [9 of the 353 open Erdős problems they tried](https://arxiv.org/pdf/2605.22763v1).

**When the goal outlasts one run, keep the state and restart the agents.** Use a
[persistent agent](#pattern-persistent-agent), and add
[short-lived workers](#pattern-persistent-lead-short-lived-workers) when its jobs get long.

### One agent decides
The model picks the next step as it goes. This fits work you cannot plan in advance.

#### One agent with tools and skills
**Flow:** Task → Agent → Answer
**Repeat:** calls tools until done
**Checked:** 2026-12-31

**How:** One loop holds the whole context and loads instructions and tools when it needs them.

**Use when:** Steps depend on each other, or everything fits in one context. Make this
your baseline for every pattern below.

**Evidence:** Across 180 configurations, multi-agent setups did
[39-70% worse on step-by-step reasoning](https://arxiv.org/abs/2512.08296v2).

**Avoid when:** Search results and logs crowd out the task, or the tool list grows past
[30-50 definitions](https://claude.com/resources/articles/building-agents-when-to-fold-subagents-into-your-main-agent-loop).

#### One agent that spawns workers
**Flow:** Lead → Worker + Worker + Worker → Lead
**Checked:** 2026-12-31

**How:** The lead calls a spawn tool with a task, the user's original request and the answer
format it wants. Each worker starts clean and returns a summary. In Claude Code, set
`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` to `1` to stop workers from
[spawning workers](https://code.claude.com/docs/en/subagents).

**Use when:** Side tasks are separate and mostly reading: research, code search, review.

**Evidence:** Anthropic's research system beat a single agent [by 90.2% on its own
test](https://www.anthropic.com/engineering/multi-agent-research-system). Multi-agent runs used
[about 15x the tokens of a chat](https://www.anthropic.com/engineering/multi-agent-research-system).

**Avoid when:** The lead cannot write a good brief. Handing off questions about facts the lead lacks
[made answers worse](/topic/multi-agent#2026-11-13-delegation-no-consistent-gain).

#### An agent that calls itself
**Flow:** Agent → Code → Copy + Copy + Copy → Agent
**Checked:** 2026-12-31

**How:** The input stays outside the prompt as a variable. The model writes code that
splits it and calls a model on each piece.

**Use when:** One input is far larger than the context window.

**Evidence:** Recursive language models handled inputs
[up to 100x beyond the context window](https://arxiv.org/html/2512.24601v2), with only one level of calls.

**Avoid when:** The input fits. The same paper found results
[slightly worse on short inputs](https://arxiv.org/html/2512.24601v2) and costs that vary widely.

### Your code decides
A script holds the plan and agents do the steps. You can test it, rerun it and predict its cost.

#### Pipeline
**Flow:** Draft → Review → Polish
**Checked:** 2026-12-31

**How:** Each step gets the output of the step before it.

**Use when:** The task splits cleanly into
[steps you know in advance](https://www.anthropic.com/engineering/building-effective-agents).

**Evidence:** Handoffs can cost more than they add. On a small model, a five-role pipeline that passed JSON cut math accuracy
[from 75.0% to 45.0%](/topic/multi-agent#2026-07-30-two-calls-beat-five-agents).

**Avoid when:** A bad early step ruins the rest, or the work must loop back. Pass every step the
full task, not only a summary.

#### Fan out and merge
**Flow:** Script → Worker + Worker + Worker → Merge
**Checked:** 2026-12-31

**How:** A loop starts one worker for each item, then one step joins the results.

**Use when:** Every item must be covered: a file audit, a migration, a large review.

**Evidence:** [The loop guarantees coverage](/topic/agent-orchestration#2026-06-30-deep-agents-dynamic-subagents);
a model that spawns workers one by one can stop early. Claude Code's workflows allow
[up to 1,000 agent calls per run](https://code.claude.com/docs/en/workflows.md).

**Avoid when:** Items depend on each other, or two workers would edit the same file.

#### Route or hand off
**Flow:** Request → Router → Specialist → Answer
**Checked:** 2026-12-31

**How:** A classifier picks one specialist. In a handoff, the current agent passes the whole
conversation to the next one.

**Use when:** Requests fall into clear kinds that need different tools or permissions.

**Evidence:** Microsoft advises [a plain dispatcher when the first message shows who should
answer](https://learn.microsoft.com/azure/architecture/ai-ml/guide/ai-agent-design-patterns), and handoff only when
that becomes clear later.

**Avoid when:** Agents can pass a request back and forth. Cap the number of handoffs.

### Something checks the work
Add this to any pattern above. It is where extra tokens buy better answers.

#### Maker and checker
**Flow:** Maker → Checker → Result
**Repeat:** until the check passes or the limit is reached
**Checked:** 2026-12-31

**How:** One agent produces, and a test, compiler or second agent accepts or returns it with reasons.

**Use when:** You can write down what correct means.

**Evidence:** Sixteen agents built a C compiler of
[100,000 lines for $20,000](https://www.anthropic.com/research/building-c-compiler). Its author says the
checker must be nearly perfect, or the agents solve the wrong problem.

**Avoid when:** The checker has no clear pass rule. Microsoft advises
[a cap on rounds and a fallback](https://learn.microsoft.com/azure/architecture/ai-ml/guide/ai-agent-design-patterns),
such as a human review, when the cap is reached.

#### Several tries, keep the best
**Flow:** Task → Try + Try + Try → Judge → Best
**Checked:** 2026-12-31

**How:** Agents solve the same task without seeing each other. A test or a judge picks one result
or merges them.

**Use when:** Checking an answer is much cheaper than finding it.

**Evidence:** GitHub's code review found
[66.2% of critical bugs with two labs' models mixed, against 61.3%](/topic/multi-agent#2026-12-02-copilot-review-mixed-reviewers),
at the same price.

**Avoid when:** You would only take a vote. Samples of one model
[repeat the same wrong answer](/topic/multi-agent#2026-12-09-extra-calls-break-even).

### The agents coordinate themselves
No one holds the full plan. This is the hardest group to debug, so come here last.

#### Team with a task board
**Flow:** Task board → Agent + Agent + Agent → Merge gate
**Repeat:** until the board is empty
**Checked:** 2026-12-31

**How:** Long-running agents claim tasks from a shared list. Each works in its own copy, and one
gate merges.

**Use when:** Large parts are independent and take hours.

**Evidence:** In two hours, 32 agents made NumPy
[18.9x faster, against 3.7x for one](/topic/multi-agent#2026-11-22-replit-swarms-scale-with-independent-work).
On Git, whose parts share files, a swarm barely beat one agent.

**Avoid when:** Parts share files or depend on each other. There, Claude Code's own guide prefers
[one session or subagents](https://code.claude.com/docs/en/agent-teams).

#### Shared findings
**Flow:** Agent + Agent + Agent → Shared store → Answer
**Repeat:** until a time limit or no new facts
**Checked:** 2026-12-31

**How:** Agents write what they learn to one store and build on each other's entries.

**Use when:** Each agent holds different evidence.

**Evidence:** When facts were split between agents, passing on facts scored
[0.96, and an open message board 0.37](https://arxiv.org/html/2611.32606).

**Avoid when:** Everyone sees the same evidence, as in most debates. Store facts with their
sources, never opinions.

#### Message bus
**Flow:** Event → Bus → Agent + Agent → Bus
**Checked:** 2026-12-31

**How:** Agents subscribe to kinds of events, and a router delivers each one.

**Use when:** Work arrives as events and you keep adding agent types, as in security alerts.

**Evidence:** Anthropic lists it for
[event-driven pipelines](https://claude.com/blog/multi-agent-coordination-patterns). We found no measured
comparison with the other patterns.

**Avoid when:** You cannot trace an event from end to end. A misrouted event fails silently.

### Agents that stay
These patterns set how long an agent lives. Combine them with any pattern above.

#### Persistent agent
**Flow:** Event or timer → Agent → Saved state
**Repeat:** sleeps until the next event
**Checked:** 2026-12-31

**How:** Something wakes the agent. It reads its goals and notes, does a step, saves and stops.
Keep the log [outside the process](https://www.anthropic.com/engineering/managed-agents), so a new one can
resume after a crash.

**Use when:** The goal outlasts one run: watching a repository, following up, a build over many sessions.

**Evidence:** Without saved progress, agents
[left features half done or called the project finished](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents).
Kept context can also mislead: over a series of tasks, DeepSeek v4 Pro
[lost 5.9 points](https://arxiv.org/abs/2611.41417v1), while two other models held level.

**Avoid when:** A scheduled script would do, or
[nobody watches its bill and actions](https://www.langchain.com/blog/building-persistent-agents).

#### Persistent lead, short-lived workers
**Flow:** Event → Lead → Worker + Worker → Lead → Saved state
**Repeat:** the lead stays, the workers end
**Checked:** 2026-12-31

**How:** One agent keeps the goals and the memory and talks to people. It hands long jobs to
background workers, which start clean, return a result and end.

**Use when:** You need both kinds. Start here: only one agent has memory to keep correct.

**Evidence:** LangChain reports that [DeepSeek's always-on agent](https://www.langchain.com/blog/building-persistent-agents)
is split this way. We found no measured comparison with the other patterns.

**Avoid when:** Jobs are small. The lead
[can do those itself](https://www.langchain.com/blog/patterns-for-building-persistent-agents).

#### Persistent team
**Flow:** Planner → Worker + Worker + Worker → Judge
**Repeat:** each cycle starts fresh from saved state
**Checked:** 2026-12-31

**How:** Roles last for days, single agents do not. Planners add tasks, workers finish them alone, and
a judge decides whether to go on. Give each role its own memory.

**Use when:** One large goal needs days of parallel work and has a strict check.

**Evidence:** Cursor ran [hundreds of workers for close to a week](https://cursor.com/blog/scaling-agents) on one browser.
Memory owned by each role beat the best other method
[by 5.69 points](https://arxiv.org/abs/2612.17124v1).

**Avoid when:** Agents would run it as equals. In Cursor's first design,
[20 agents worked at the pace of two or three](https://cursor.com/blog/scaling-agents).

## State of the art
Orchestration is converging on **coordination written as code**. Harnesses
drive fan-out from a program (Deep Agents' dynamic subagents), generate a
harness per task, or let a plain script spawn Claude Code, Codex, and other
agents side by side. Control flow becomes deterministic, testable code around
non-deterministic agents.

**The harness can matter more than the model, and the right preset depends on
model tier.** Swapping the harness moved one open-weight model from 30% to 81%
task completion, and Hugging Face now trains RL adapters that tune a model to
one harness. On frontier models the trend reverses: Freehand, which gives the
model only a shell, its own memory, and a cost meter, beat every first-party
harness in 11 of 11 settings at 49% lower cost, while prescriptive harnesses
still won on lower-tier models.

**Topology is a cost decision.** A central orchestrator is easy to trace but
is a bottleneck; removing it cut task cost about 50% in one study. The value
sits in the interface contracts between agents, and schema-valid output still
does not mean task-correct output.

**The runtime substrate is load-bearing.** Where each sub-agent runs, what
state it sees, and how work survives a crash decide reliability. Options span
a Postgres recipe (`SKIP LOCKED` dispatch, checkpoints, leases), queues with
dead-letter states, and coordinators that compile a workflow into an
immutable plan. Recovery is getting finer: re-running only a failed node's
descendants recovered every task in one benchmark versus 55% for
whole-trajectory replay.

**Harnesses are becoming managed platforms.** Microsoft's Agent Framework and
Foundry Hosted Agents are GA, LangChain's Managed Deep Agents is in beta, and
OpenAI sells the Codex harness as a service. Large internal platforms such as
iFood's turn repo chores across 15,000 repositories into API calls.

The open question is which layer to own. Managed runtimes remove the plumbing
but tie durable state, memory, and evals to one vendor. Code-driven,
provider-agnostic orchestration keeps you portable at the cost of running the
substrate yourself.

## Trade-offs
A central orchestrator is easy to trace and debug but caps throughput and adds a
bottleneck; decentralized topologies scale and cut cost but are harder to observe
and can deadlock or diverge. Generated orchestration adapts per task but is less
predictable and harder to test than a fixed graph. More agents and more
coordination nearly always cost more tokens and latency, so the pattern only
pays off when the task genuinely decomposes and the handoffs are cheap and
well-typed — otherwise the orchestration overhead is pure loss.

A managed runtime removes the queue, checkpoint, and sandbox plumbing but
couples durable state and evals to one vendor's platform.

## Why it matters for platform engineers
This is distributed-systems design wearing an LLM hat: topology choice,
backpressure, handoff schemas, and failure isolation. The actionable stance is
to default to a single agent, reach for orchestration only when a task
decomposes cleanly, start with one lead that spawns workers because it is the
easiest shape to trace, and measure (see
[agent benchmarks](/topic/agent-benchmarks)) that the multi-agent version
actually beats the single-agent baseline on cost and reliability before you ship
it.
