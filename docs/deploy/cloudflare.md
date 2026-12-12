# Deploying to Cloudflare

One-time setup (bucket, credentials, secrets, DNS cutover) lives in
`MIGRATION-CLOUDFLARE.md` at the repo root. This is the steady-state deploy.

## What runs

`.github/workflows/deploy-cloudflare.yml` runs on every push to `main` and on
manual dispatch. There is no PR preview deployment.

```text
scripts/build_site.py        -> public/   (regenerates static pages, stages web/)
scripts/build_served_data.mjs-> data/served/*.json (precomputed multi-file reads)
scripts/r2_sync.py           -> R2 data/<key>      (EXACT_FILES + TOP_LEVEL_DIRS only)
wrangler deploy              -> Worker + Workers Assets
```

Order matters: the Worker preloads R2 keys synchronously, so a handler whose key
was not published reads as a missing file.

`data/served/` is build output and is gitignored. The handlers prefer a
`served/*.json` file over the source data, so `build_served_data.mjs` empties
the directory before it computes anything. Do not commit the directory.

## What each surface costs

- **Leaf pages** (`/story/<id>`, `/daily/<date>`, `/storyline/<slug>`, ...)
  are static assets served before the Worker runs, so they cost no Worker
  requests. `scripts/build_site.py` moves them from `public/web/` to their URLs
  (`LEAF_PAGE_DIRS`), and `html_handling: auto-trailing-slash` serves
  `<dir>/<name>.html` at `/<dir>/<name>`.
- **Shells and indexes** (`/`, `/ko`, `/daily`, `/skills`, `/playbook/...`)
  stay under `public/web/` and run the Worker, which serves them through the
  route table in `worker/src/index.js` (`STATIC_REWRITES`). Each one is a Worker
  request (Workers Free: 100,000 a day, account-wide). Adding a page means
  adding a route there, and a leaf directory to `LEAF_PAGE_DIRS`.
- **APIs** are modules the Worker imports from `api/`. Each route's `preload([...])`
  list must be a subset of the R2 allowlist.
- **Data** is only what `scripts/r2_sync.py` publishes. Heavy runtime dirs
  (`data/raw`, `data/quality`, `data/cache`, ...) never reach R2 or `public/`.

## Checks

`python scripts/check_deploy_artifacts.py` (CI) enforces requirements hygiene,
the Worker bundle budget, the Workers Assets 20,000-file ceiling, and that no
`api/` subdirectories creep in.

## Limits worth knowing

- Workers Assets: 20,000 files on Workers Free (100,000 on Paid), 25 MiB per file.
  The staged `public/` tree was 16,234 files on 2026-12-12, and 14,682 once
  `web/og/` stopped being copied twice (it is staged only at `/og/`). It grows
  by about 200 pages a day. `check_deploy_artifacts.py` counts `web/`, which
  leaves out the root asset copies.
- Worker script: 10 MB compressed (ours is ~60 KB).
