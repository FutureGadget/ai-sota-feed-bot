# Reliable Workflow Triggers via cron-job.org

This runbook sets up external, free, reliable cron triggers for GitHub Actions
workflows using [cron-job.org](https://cron-job.org). Currently used for:

- **Feed publish** (`feed-full-publish.yml`) — every hour
- **Email digest** (`email-digest.yml`) — daily at 23:00 UTC (08:00 KST) + weekly Friday at 23:00 UTC (Saturday 08:00 KST)

## Why this exists
GitHub Actions `schedule` events are **best-effort**: scheduled runs are queued
on shared infrastructure, deprioritized under load, and whole hours are silently
dropped (see `docs/design-docs/decision-log.md`, 2026-06-14). The in-repo cron
was moved off `:00` to `37 * * * *` to dodge the worst congestion, but GitHub
still does not guarantee a dependable cadence. This external ticker calls the
workflow's `workflow_dispatch` endpoint on a real hourly tick, independent of GitHub's
schedule queue.

- **Vercel Cron was rejected:** free on Hobby but capped at **once per day**
  (hourly expressions fail at deploy); hourly needs the $20/mo Pro plan.
- **cron-job.org** is free, requires no infrastructure, and fires reliably.

The GitHub `schedule:` trigger has been **removed** from both workflows —
cron-job.org is the sole trigger. The workflows only expose `workflow_dispatch`.

---

## 1) Create a GitHub fine-grained Personal Access Token

The ticker authenticates as you to dispatch the workflow. Use a **fine-grained**
PAT scoped to *only this repo* with the minimum permission.

1. GitHub → Settings → Developer settings → **Fine-grained tokens** → *Generate new token*.
2. **Resource owner:** `FutureGadget`.
3. **Repository access:** *Only select repositories* → `FutureGadget/ai-sota-feed-bot`.
4. **Repository permissions:** **Actions → Read and write**. (Leave everything
   else "No access". `workflow_dispatch` requires Actions: write.)
5. **Expiration:** pick a date you'll remember to rotate (e.g. 90 days). Set a
   calendar reminder — when it expires the trigger silently stops and you fall
   back to GitHub's best-effort `:37` schedule.
6. Generate and **copy the token** (`github_pat_…`). You won't see it again.

> ⚠️ This token is a secret. It lives only in cron-job.org — never commit it,
> and never paste it into the repo.

---

## 2) Create the cron job on cron-job.org

1. Sign up / log in at [cron-job.org](https://console.cron-job.org).
2. **Create cronjob**.
3. **Title:** `llm-digest feed publish`.
4. **URL:**
   ```
   https://api.github.com/repos/FutureGadget/ai-sota-feed-bot/actions/workflows/feed-full-publish.yml/dispatches
   ```
5. **Schedule:** *Every hour* at minute `0`
   (cron-job.org's pattern editor: minutes = `0`, hours = `*`).
6. Expand **Advanced settings**:
   - **Request method:** `POST`
   - **Headers** (add each as a key/value):
     | Header | Value |
     |---|---|
     | `Accept` | `application/vnd.github+json` |
     | `Authorization` | `Bearer github_pat_…` (your token from step 1) |
     | `X-GitHub-Api-Version` | `2026-03-10` |
     | `User-Agent` | `cron-job.org` |
   - **Request body:**
     ```json
     {"ref":"main"}
     ```
     Omitting `inputs` intentionally uses the workflow defaults: the
     GitHub-hosted standard runner with publishing enabled. For a manual smoke
     test, use the Actions UI and select `dry_run`; do not add that input to the
     production cron-job.org request.
   - **Treat as success:** HTTP status `200-299`. With API version `2026-03-10`
     a successful dispatch returns **`200 OK`** with the run's details; the older
     `2022-11-28` returned `204 No Content` and is retired on 2028-03-10.
7. **Save** and enable.

> `User-Agent` is required — GitHub's API rejects requests without one.

---

## 3) Verify

1. In cron-job.org, use **Run now** (or **Test run**) on the job.
2. Expect HTTP **200** (or **204** on the old `2022-11-28` version). (Common failures: `401` = bad/expired token; `403` =
   token missing Actions:write or wrong repo scope; `404` = workflow filename or
   `owner/repo` typo; `422` = bad `ref` or malformed JSON body.)
3. In GitHub → Actions → **AI Feed Full Publish**, confirm a new run appears
   with event **`workflow_dispatch`** (not `schedule`).
4. After several hours, the run list should show one `workflow_dispatch` run
   about every hour.

---

## 4) Operations

- **Monitoring:** cron-job.org emails on repeated failures (enable in the job's
  notification settings). The most likely failure is **PAT expiry**.
- **Rotation:** when the PAT nears expiry, generate a new one (step 1) and update
  the `Authorization` header (step 2). No repo change needed.
- **Pause:** disable the cron-job.org job to stop external triggering. The feed
  workflow has no in-repository `schedule:` fallback.
- **Rollback (remove entirely):** delete the cron-job.org job and revoke the PAT.
  To keep publishing, first restore a GitHub `schedule:` trigger or arrange a
  replacement dispatcher.

---

## Email Digest Trigger

The email digest workflow (`email-digest.yml`) has two send times
(2026-11-20). The `slot` input picks one; with no `slot` the run is the
original 23:00 UTC send, so a body without it keeps the pre-2026-11-19
behaviour:

| Job | When (UTC) | Lands | Body |
|---|---|---|---|
| 1. Daily, original send | every day 23:00 | 08:00 KST | `{"ref":"main","inputs":{"kind":"daily"}}` |
| 2. Weekly, original send | Friday 23:00 | Saturday 08:00 KST | `{"ref":"main","inputs":{"kind":"weekly"}}` |
| 3. Daily, US morning | every day 11:30 | 06:30 EST / 07:30 EDT | `{"ref":"main","inputs":{"kind":"daily","slot":"us"}}` |
| 4. Weekly, US morning | Saturday 12:00 | Saturday 07:00 EST | `{"ref":"main","inputs":{"kind":"weekly","slot":"us"}}` |

The original send goes to every Korean reader and to every English reader who
did not pick the US-morning time, which includes everyone who subscribed
before the choice existed. The US-morning send goes only to the
`EMAIL_SEGMENT_ID_EN_US` segment and is a no-op (`reason=not_configured`) until
that secret is set. Each edition has its own already-sent cursor in
`data/email/state.json`, so a duplicate trigger is a no-op. Storyline follow
alerts ride the original daily run only.

**Status (2026-11-20): jobs 3 and 4 exist with the bodies above but are
disabled.** Resend's free plan caps segments at 3 (General, Korean readers,
Storyline followers), so there is no `EMAIL_SEGMENT_ID_EN_US` segment yet.
Jobs 1 and 2 serve every reader. To turn the US-morning send on:

1. Free a segment or move to a Resend plan with more segments, then create the
   US-morning segment.
2. Set its id as `EMAIL_SEGMENT_ID_EN_US` in GitHub Actions secrets and in the
   Cloudflare Worker secrets.
3. Confirm `/api/client-config` lists `email_send_slots: ["kst","us"]`.
4. Enable jobs 3 and 4 on cron-job.org.

For every job:

1. **URL:**
   ```
   https://api.github.com/repos/FutureGadget/ai-sota-feed-bot/actions/workflows/email-digest.yml/dispatches
   ```
2. **Request method:** `POST`
3. **Headers:** same four as the hourly feed job (reuse the same PAT).
   The quickest way to make jobs 3 and 4 is **Clone** on jobs 1 and 2, then
   change the schedule and the body.
4. **Request body:** from the table above.
5. Save and enable.

### Verify

Same procedure as the hourly feed job:
1. **Run now** on each job → expect HTTP **200**.
2. In GitHub → Actions → **AI Feed Email Digest**, confirm new
   `workflow_dispatch` runs appear.
3. The `inputs.kind` value drives mode selection, bypassing the cron-expression
   sniffing in the workflow (the `INPUT_KIND` env var takes priority).

### Notes

- The same GitHub PAT works for every job (it has Actions:write on the repo).
- The GH `schedule:` entries have been **removed** from both workflows.
  cron-job.org is the sole trigger. If you need to pause email sends, disable
  the jobs on cron-job.org (or trigger manually via `workflow_dispatch`).

---

## Skill Radar Trigger

`skills-refresh.yml` (the Skill Radar census, rising board and new-skill launch
detection) is dispatched the same way, every six hours. GitHub's own schedule
ran it once a day from 2026-12-01 to 12-04, so launches reached the feed up to a
day late.

1. **Title:** `llm-digest skill radar`.
2. **URL:**
   ```
   https://api.github.com/repos/FutureGadget/ai-sota-feed-bot/actions/workflows/skills-refresh.yml/dispatches
   ```
3. **Schedule:** custom, minutes = `50`, hours = `1,7,13,19` (UTC). The `:50`
   offset keeps it away from the feed ticker at `:00` and the model radar at `:20`.
4. **Request method:** `POST`.
5. **Headers:** same four as the hourly feed job (reuse the same PAT).
6. **Request body:** `{"ref":"main"}`.
7. Save and enable, then **Run now**: expect HTTP **200** and a new
   `workflow_dispatch` run under GitHub → Actions → **Skill Radar Refresh**.

The workflow has no `schedule:` of its own. Its `concurrency` group queues an
overlapping run, so a manual dispatch during a ticker run is safe.

---

## Related
- `.github/workflows/feed-full-publish.yml` — the hourly feed workflow.
- `.github/workflows/email-digest.yml` — the email digest workflow.
- `.github/workflows/skills-refresh.yml` - the Skill Radar workflow.
- `docs/design-docs/decision-log.md` — 2026-06-14 entries (cron `:37` move; this trigger).
