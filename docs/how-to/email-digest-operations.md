# Email digest — go-live & operations

How to turn on, verify, and operate the email digest (Resend). Spec:
`docs/product-specs/email-digest.md`; plan: `docs/exec-plans/active/v2.2-email-digest.md`.

## Configuration (where each var lives)

| Var | Where | Type | Needed for |
|---|---|---|---|
| `EMAIL_API_KEY` | Vercel **and** GitHub Actions | Vercel env / GH **Secret** | signup + send |
| `EMAIL_SEGMENT_ID` | GitHub Actions | **Secret** | send only (broadcast target) |
| `EMAIL_FROM` | GitHub Actions | **Variable** (`vars.`) | send only — e.g. `LLM Digest <digest@llm-digest.com>` |
| `EMAIL_TOPIC_ID` | GitHub Actions (optional) | Secret | per-topic unsubscribe |
| `EMAIL_TOPIC_ID_{DAILY,WEEKLY}_<LANG>` | Worker **and** GitHub Actions (optional) | Worker secret / GH **Secret** | One topic pair per other language (`KO`, `RU`, `ZH_TW`) inside `EMAIL_SEGMENT_ID`. Signup opts the reader in to their language's pair; the send targets it. Unset = that edition is off |

Plus `config/email.yaml → enabled: true` (the second send gate) and a **verified
domain** in Resend for the `EMAIL_FROM` address.

Registration needs only `EMAIL_API_KEY` (Resend contacts are global). A
segment id is a *send-time* concern, so signup and sending are decoupled.

## Go-live sequence

1. Verify the `EMAIL_FROM` domain in Resend (SPF/DKIM/DMARC records → "Verified").
2. Set the env vars above; `config/email.yaml → enabled: true`.
3. **Merge to main** — production Vercel deploy makes the signup form live, and
   the scheduled send runs from main.
4. **Redeploy Vercel** if the env vars were added after the last deploy (env
   changes only apply to new deployments).
5. Verify signup (below), then a `dry_run` send, then a real send.

## Verify signup

After the deploy carries `EMAIL_API_KEY`:

```bash
curl -i -X POST https://www.llm-digest.com/api/subscribe \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@yourdomain.com"}'
```

- `200 {"ok":true}` → the address appears in Resend → Contacts. ✅
- `503 {"error":"not_configured"}` → `EMAIL_API_KEY` not on the deploy → redeploy.
- `400 {"error":"invalid_email"}` → malformed address.

Or use the 🔔 menu on the site (the inline email form renders when the key is set).

## Verify sending

Actions → **AI Feed Email Digest** → **Run workflow**:

1. `dry_run: true` — renders the HTML into the job log, **sends nothing, touches
   no cursor**. Eyeball it.
2. `dry_run: false` — real broadcast to the segment. Subscribe your own address
   first so there's a recipient; check your inbox + the unsubscribe link.

Greppable run signals from `publish/publish_email.py`:
`email_sent=true` / `email_skipped=true reason=…` / `email_send_skipped=true reason=disabled_or_no_api_key`.

## Cadence

- Daily brief: `0 23 * * *` (lands 08:00 KST next morning), after the daily
  recap routine (due from 21:00 UTC, 06:00 KST).
- Weekly recap: `0 23 * * 5` (Fri 23:00 UTC → Sat 08:00 KST), after the Sat
  06:00 KST weekly recap routine — selected via the `kind=weekly` dispatch input.

Both read whatever the hourly pipeline already committed; they never run on the
hourly schedule.

## Recap publish guard

Before each send, `publish/recap_guard.py` checks that the recap the digest
should carry is on `main`. The daily recap for a UTC day is due from 21:00 UTC
of that day; the weekly recap from Friday 21:00 UTC. When a due recap is
missing, the run recovers it before it sends anything:

| The guard finds | It does |
|---|---|
| An open pull request titled `daily recap: <date>` (or `weekly recap: <week>`) from this repository, touching only recap paths, no conflict, the `quality` check and every other check passed | Marks it ready, rebase-merges it (up to 3 attempts), starts `deploy-cloudflare.yml` |
| That pull request with checks still running | Waits and looks again every 60 seconds |
| No usable pull request | Waits and looks again every 60 seconds: the routine may still publish |
| Still no recap after 75 minutes | Emails `EMAIL_TEST_TO` a "Recap missing at send time" notice. The send step still runs: it mails the newest recap only if that recap was never sent. The run ends failed |
| The recap on `main` | Waits up to 20 minutes for a successful deploy that holds it, so the links in the email resolve, then sends |

The numbers and the required check are `recap_guard` in `config/email.yaml`. A
dry run only reports the missing recap; a test send skips the guard.

Run signals: `recap_guard_ok=true recovered=none|pr deployed=true|false`,
`recap_guard_step=merge|wait reason=...`, `recap_guard_failed=true`.

Do not dispatch the workflow by hand while a run is waiting and another is
queued: GitHub keeps one queued run per group and drops the older one.

**When a "Recap missing at send time" email arrives.** Publish the recap (run the routine, or
merge its pull request), then run the `AI Feed Email Digest` workflow with the
same `kind`. `python publish/recap_guard.py --kind daily --check` prints the
missing recap and changes nothing.

## Send health alert

`publish/email_health.py` runs at the end of `feed-ops-summary.yml` (daily
12:30 UTC) and reads Resend only. It emails `EMAIL_TEST_TO` one alert when, in
the last 26 hours:

- an edition that sent a daily brief in the week before sent none (checked
  every day), or a weekly recap (checked on Saturdays, UTC);
- a broadcast was created and is still not sent an hour later;
- any send had bounces, spam complaints or failed deliveries.

It sends nothing on a healthy day, so the plus-addressed test contacts are no
longer needed to watch each language: `email-topics.yml` with `action=cleanup`
removes them. It cannot see how an email looks; use a `test_send` run of
`email-digest.yml` for that. An edition whose last reader leaves stops sending
on purpose, and is reported for up to a week until it drops out of the history.
Log lines: `email_health ok=true problems=0`, `email_health_problem: ...`,
`email_health_skipped=true reason=not_configured`.

## A send is never repeated

The cursor in `data/email/state.json` is the first guard. The second is the
provider: before sending an edition, the run lists the Resend broadcasts, and
an edition whose broadcast name (the digest kind, the recap id and the edition
tag) already left draft is not sent again. Its digest cursor is written instead
(`email_skipped=true reason=already_sent_provider cursor_recovered=true`); the
storyline cursor is left alone, so a storyline line can repeat once.
`--force` skips both guards.

## Troubleshooting

- **No-op despite env set** → `config/email.yaml` still `enabled: false`, or the
  change isn't on main yet (the cron runs from main).
- **`resend requires EMAIL_SEGMENT_ID and EMAIL_FROM`** → add the missing send
  var (segment as a Secret, from as a Variable).
- **Mail in spam** → domain not fully verified, or new-domain reputation; our
  bodies already include Resend's `{{{RESEND_UNSUBSCRIBE_URL}}}` token.
- **Same-day re-run sends nothing** → `data/email/state.json` guard
  (`last_sent_date` / `last_sent_week`); use the `--force` CLI flag to override.

## Other languages (Korean, Russian, Chinese)

Every edition lives in the one `EMAIL_SEGMENT_ID` segment. English readers are
opted in to the shared daily and weekly topics; a Korean, Russian or Chinese
reader is opted out of those and opted in to their language's own pair. No
language has a segment of its own: the free plan caps segments at 3.

1. Create the pair with the **Email topics** workflow, `action=setup`, and set
   the secrets it prints in GitHub and the Worker.
2. Check routing with `action=test-send edition=<lang>` before real readers
   join; `action=cleanup` removes the test contacts.
3. After a send, the job log shows `email_routed_check edition=<lang> ...
   recipients=N` and `email_sent=true kind=daily locale=<lang>`.
   `reason=no_topic_subscribers` means nobody reads that edition yet.

To move an existing reader to another language, opt them in to that
language's pair and out of their old one in Resend (or have them sign up again
with the other language), and set their `edition` property.

