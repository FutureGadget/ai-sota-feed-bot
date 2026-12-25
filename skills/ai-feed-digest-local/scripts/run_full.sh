#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/../../.."

LOCK_DIR=".run_full.lock"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "FULL_RUN_SKIPPED: another run_full.sh execution is already in progress"
  exit 0
fi
cleanup() { rmdir "$LOCK_DIR" 2>/dev/null || true; }
trap cleanup EXIT

source .venv/bin/activate

if [ "${AUTO_PUSH_RUNTIME:-1}" = "1" ]; then
  git rev-parse --is-inside-work-tree >/dev/null
fi

PREEXISTING_DIRTY=0
if ! git diff --quiet || ! git diff --cached --quiet; then
  PREEXISTING_DIRTY=1
fi

if [ -f .env ]; then
  set -a
  source .env
  set +a
fi

# Sync first while worktree is still clean to avoid data-file rebase conflicts later.
if [ "${AUTO_PUSH_RUNTIME:-1}" = "1" ] && [ "$PREEXISTING_DIRTY" = "0" ]; then
  git pull --rebase
fi

COLLECT_BYPASS_COOLDOWN=${FULL_RUN_BYPASS_COOLDOWN:-0} python collectors/collect.py
python pipeline/source_health.py update
python pipeline/source_alerts.py
# Hacker News votes for the last three days of HN stories
# (data/processed/hn_signal.json), read by the recap bundles and the traction
# step below. Never blocks the feed.
python pipeline/hn_signal.py refresh || echo "hn_signal_step_failed=1"

# One edition builder. The collector writes raw, the builder applies the
# deterministic editorial policy + Jev gate, then ranks and publishes.
: "${TIER0_INCREMENTAL:=1}"
: "${TIER0_INCREMENTAL_SKIP_NO_DELTA:=1}"

DIGEST_LOG="$(mktemp -t build_digest.XXXXXX.log)"
TIER0_INCREMENTAL="$TIER0_INCREMENTAL" TIER0_INCREMENTAL_SKIP_NO_DELTA="$TIER0_INCREMENTAL_SKIP_NO_DELTA" \
  python pipeline/build_digest.py | tee "$DIGEST_LOG"

if grep -q "tier0_incremental_skip=true" "$DIGEST_LOG"; then
  echo "FULL_RUN_NO_DELTA_SKIP=true"
  exit 0
fi

# Sanity check: latest.json must be valid JSON before publishing.
python3 - <<'PY'
import json
from pathlib import Path
p = Path('data/processed/latest.json')
json.loads(p.read_text(encoding='utf-8'))
print('latest_json_valid=true')
PY

# Outside pickup for the Brief's cards (GitHub stars, Hugging Face paper
# upvotes, and the HN points read above) into data/processed/traction.json and
# each card's `traction`. A card from an open route whose pickup crossed a
# threshold is rescored (config/reader_rank.yaml score.vouch). The recap
# candidates in the judged pool are looked up too, so recap builds stay
# offline. Never blocks the feed.
python pipeline/traction.py refresh || echo "traction_step_failed=1"

# build_digest.py above already wrote the Haiku card summaries (pipeline/summaries.py,
# data/processed/summaries.json) into latest.json, the run snapshot and the Brief
# ledger, so the localized builders below translate the new English text. Keep it after
# build_digest.py: a card's translation is keyed by a hash of that text.
# Localized live-feed card and Editor's Desk title translations are optional and
# translation-provider gated. Missing credentials must never block the English
# hourly feed publish.
if [ "${STATIC_I18N_RECOVERY_BLOCKED:-0}" = "1" ]; then
  echo "localized_feed_step_skipped=true reason=unpersisted_static_usage_or_dry_run"
elif [ "${LOCALIZED_FEED_ENABLED:-1}" = "1" ]; then
  # No --locale: each builder runs every localized edition in config/locales.json.
  # They share the translation ledger's monthly cap, so a later language can run out first.
  python pipeline/build_localized_feed.py || echo "localized_feed_step_failed=1"
  python pipeline/build_localized_updates.py || echo "localized_updates_step_failed=1"
else
  echo "localized_feed_step_skipped=true reason=disabled"
fi

# Capture this run's stories into the durable store and refresh static pages
# (/story/<sid>, recap pages, sitemap) before runtime snapshots get pruned.
# Storyline generation is intentionally owned by the Claude Code
# storyline-scout + storyline-editor routine, not this hourly workflow.
python pipeline/story_store.py sync
# Watchlist entity index (data/watch/index.json, web/watch-data.json): which
# stored stories are news about a thing readers can watch. Never blocks the feed.
python pipeline/watch.py build || echo "watch_index_step_failed=1"
# The home page's lesson of today and tomorrow (data/lesson/shown.json), which
# the render below reads. This run is its only writer. Never blocks the feed.
python pipeline/home_sections.py record || echo "lesson_record_step_failed=1"
python pipeline/render_static_pages.py
# The newest daily recap in each language, for /api/daily?locale= (the
# subscribe page's sample). Never blocks the feed.
python pipeline/recap_i18n.py latest || echo "recap_latest_step_failed=1"

# Processed snapshots are tiny and keep their archive; there is no Tier-1
# snapshot directory anymore.
: "${PROCESSED_RUN_RETENTION_DAYS:=45}"
: "${WEEKLY_ARCHIVE_AFTER_DAYS:=365}"
python pipeline/prune_runtime_data.py \
  --processed-days "$PROCESSED_RUN_RETENTION_DAYS" \
  --weekly-archive-after-days "$WEEKLY_ARCHIVE_AFTER_DAYS"

# Optional local->GitHub sync for Vercel auto-deploy (enabled by default)
if [ "${AUTO_PUSH_RUNTIME:-1}" = "1" ]; then
  git add data/ web/
  if git diff --cached --quiet; then
    echo "runtime_push_skipped=true reason=no_runtime_changes"
  else
    # Commits what is staged, rebases over what the routines published meanwhile, and retries the push.
    bash scripts/git_commit_runtime.sh "chore(data): refresh feed artifacts $(date +%F\ %H:%M)"
  fi
  # The records of translation batches whose results are on main now.
  if [ "${TRANSLATION_BATCHES:-0}" = "1" ]; then
    python pipeline/translation_batches.py prune || echo "translation_batches_prune_failed=1"
  fi
fi

echo "FULL_RUN_OK"
