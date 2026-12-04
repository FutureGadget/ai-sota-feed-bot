# Turn on push notifications

Push notifications ([spec](../product-specs/push-notifications.md)) ship
switched off. They need one VAPID key pair: the public half goes to the Worker,
the private half to GitHub Actions. Do this once.

## What you need

| name | where | secret? | used by |
| --- | --- | --- | --- |
| `VAPID_PUBLIC_KEY` | `worker/wrangler.jsonc` `vars` | no | `/api/client-config` (the browser subscribes with it) and `/api/push` (503 while empty) |
| `VAPID_PRIVATE_KEY` | GitHub Actions secret | yes | `pipeline/push_notify.py` signs each push with it |
| `CLOUDFLARE_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | GitHub Actions secrets | yes | already set for the deploy; the sender reads and writes `push/` in the same bucket |

The R2 token needs Object Read and Write on `llm-digest-data`, which the deploy
token already has.

## Steps

1. Generate the key pair on your own machine:

   ```sh
   npx web-push generate-vapid-keys
   ```

   It prints a Public Key (87 characters) and a Private Key (43 characters),
   both base64url. Do not paste the private key into a file in the repository
   or into a chat.

2. Store the private key as a GitHub secret. `gh` reads it from standard input,
   so it never lands in your shell history:

   ```sh
   gh secret set VAPID_PRIVATE_KEY
   ```

3. Put the public key in `worker/wrangler.jsonc`:

   ```jsonc
   "VAPID_PUBLIC_KEY": "<Public Key>"
   ```

   Commit and push it. It is public by design. Do not use
   `wrangler secret put` for it: a secret and a var with the same name make the
   deploy fail.

4. Check the rate limit binding. `worker/wrangler.jsonc` declares
   `PUSH_LIMITER` with `namespace_id` `1101`. If another Worker in the account
   already uses `1101`, pick another number; bindings that share an id share
   counters.

5. After the deploy, confirm the key is served:

   ```sh
   curl -s https://www.llm-digest.com/api/client-config | jq .push
   ```

6. On a phone, open the Home Screen app, tap **Turn on** on the card (or use
   Editor's Desk, Notifications), and allow notifications.

7. Run the sender once without sending:

   ```sh
   gh workflow run push-notify.yml -f dry_run=true
   ```

   The log shows `push_run subs=1 ...`. The first real run (after the next
   deploy) only records the cursor and sends nothing; pushes start with the
   run after it.

## Reading the logs

Each run prints `push_run subs=N events=N bootstrap=0|1 deliveries=N` and then
`push_sent=N push_failed=N push_pruned=N push_held=N`. `push_pruned` counts
subscriptions deleted after the push service answered 404 or 410 (the reader
turned notifications off in Settings or removed the app), or because their keys
could not encrypt a message. A run that cannot read `push/state.json` for any
reason other than "not found" fails loudly rather than starting over. `push_held` counts
events waiting for quiet hours or the daily cap to end.

Without `VAPID_PRIVATE_KEY` or the R2 secrets the job prints
`push_skipped reason=missing_env names=...` and succeeds.

## Turning it off

- Stop sending: delete the `VAPID_PRIVATE_KEY` secret. The job no-ops.
- Hide every surface: set `VAPID_PUBLIC_KEY` back to `""` and deploy.

## Rotating the keys

A browser subscription is bound to the public key it was made with. Push
services reject a push signed with another key (403), which the sender counts
as failed but does not prune. To rotate, set both new keys and delete every
object under `push/subs/` in the bucket. A reader's page notices the old key on
their next visit, subscribes again with the new one and saves a new record, so
readers who do not open the app get nothing until they do.
