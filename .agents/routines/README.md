# Repository-owned agent routines

This directory is the source of truth for externally scheduled agent routines.
Each routine separates harness configuration from agent-visible context:

```text
.agents/routines/<routine>/
├── harness.yaml  # scheduler-only metadata; never injected into agent context
└── prompt.md     # the routine prompt the agent receives
```

`harness.yaml` is the version-controlled backup and source of truth for
scheduler setup:

```yaml
schema_version: 1
id: stable-machine-id
name: Human-readable scheduler name
description: Short purpose

schedule:
  cron: "0 19 * * 5"
  timezone: Asia/Seoul
  enabled: true

execution:
  environment: cloud

repository:
  slug: FutureGadget/ai-sota-feed-bot
  default_branch: main

permissions:
  git_push: unrestricted

agent:
  prompt_file: prompt.md
```

The scheduler must:

1. Read `harness.yaml`.
2. Provision the declared schedule, environment, repository checkout, and
   permissions.
3. Start the agent with `prompt.md` as the routine prompt.
4. Never inject `harness.yaml` into agent context.

## The prompt a scheduler stores

A scheduler that stores its own prompt text (a Claude Code scheduled task)
stores only this pointer, never a copy of `prompt.md`:

```text
# <Routine name>

In the FutureGadget/ai-sota-feed-bot repository on main, run
.agents/routines/<routine>/prompt.md exactly as written. Read it fresh on
every run.

If that file is missing, stop and report it.
```

A stored copy does not change when `prompt.md` changes. When you add or edit
a routine, open its scheduled task and check that it holds the pointer.

Harness rules:

- `cron` uses the standard five-field format: minute, hour, day of month,
  month, day of week.
- `timezone` must be an IANA timezone name. Do not encode a fixed UTC offset.
- Provider-specific job IDs, credentials, and delivery settings remain outside
  the repository.
- `execution.environment: cloud` requires the scheduler to launch the routine
  in its cloud execution environment, not a local interactive session.
- `execution.environment: local` requires the named local scheduler to run
  against its configured local checkout. Local routines may declare required
  capabilities such as browser and network access; these remain harness
  metadata and are not injected into agent context.
- `execution.device: owner_computer` (with `environment: cloud`) runs the
  routine in a cloud session linked to the owner's computer, so it can use the
  owner's logged-in browser; `capabilities` names what it needs there
  (`browser`). The scheduler must create the job with the owner's computer
  required. A run while that computer is asleep or offline reports the browser
  unavailable and changes nothing.
- `schedule.delivery: best_effort` records that the local scheduler may run
  near, rather than exactly at, the cron minute.
- `repository.slug` identifies the repository the scheduler must check out.
- `permissions.git_push: unrestricted` means the scheduler must grant the
  routine permission to push any branch in the named repository, including its
  default branch.

`prompt.md` contains only agent-relevant parameters, outputs, stop conditions,
and reporting requirements. Shared agent execution and publishing behavior
belongs in `COMMON.md`. Domain-specific task knowledge — steps, commands,
schemas, thresholds, editorial guidance — belongs in the referenced
`.agents/skills/*/SKILL.md`: a prompt tells the agent which skills to run in
what order and what it overrides (e.g. a single combined commit), and never
restates the skill's steps (see AGENTS.md → Working Rules).

## Editorial discovery after publication

The Editor's Desk catalog is derived by `lib/editorial-catalog.js` from the
published indexes and their canonical records in each deployment. Existing
routine validation, compile, stage and push steps remain sufficient; there is
no separate updates manifest to author or commit, and no scheduler change.
New editions and pages are included automatically. Input bundles, pending
narrative sidecars and Lab drafts are excluded. See the producer coverage and
lifecycle contract in `docs/product-specs/nav-update-indicators.md` before
changing a producer's output format or adding another content type.
