"""Render recaps + story permalinks to static HTML + sitemap for SEO/previews.

The /daily and /weekly pages are client-rendered JS shells, so crawlers and
link unfurlers see "Loading…" instead of content. This script turns the recap
JSON the pipeline already commits (``data/daily/<date>.json``,
``data/weekly/<week>.json``) and the durable story store
(``data/stories/<YYYY-MM>.json``, see ``pipeline/story_store.py``) into fully
static, indexable pages:

- ``web/daily/<date>.html``    served at ``/daily/<date>``
- ``web/daily/index.html``     the latest edition, served at bare ``/daily``
- ``web/weekly/<week>.html``   served at ``/weekly/<week>``
- ``web/weekly/index.html``    the latest edition, served at bare ``/weekly``
- ``web/story/<sid>.html``     served at ``/story/<sid>``
- ``web/storyline/<slug>.html`` served at ``/storyline/<slug>``
- ``web/og/<kind>-<ident>.png`` per-edition share cards (see ``og_cards.py``)
- ``web/sitemap.xml``          served at ``/sitemap.xml``
- ``web/robots.txt``           served at ``/robots.txt``

It also splices a crawler-visible snapshot of the top ranked items into the
marker region inside ``web/index.html`` (see ``seed_feed_shell``), so the /
feed no longer unfurls or indexes as an empty "Loading…" shell.

Story pages are the durable landing target for shares (``api/share.js``
redirects there) and give every story that made the published feed an
indexable page with internal links (related stories, recap pages), so search
and share traffic land on llm-digest.com instead of expiring with feed
retention.

Storyline pages are the SEO surface for the "what happened next" threads: one
static page per timeline file in ``data/storylines/`` (those are never pruned,
so shared links keep working), with the agent-written editorial overlay and the
day-by-day item list rendered server-side. A minimal Follow button mirrors the
localStorage contract of the dynamic ``web/storyline.html`` shell.

Each page carries a real <title>, meta description, canonical URL, Open
Graph/Twitter cards (defaulting to the branded ``/og-default.png`` card),
NewsArticle + BreadcrumbList JSON-LD, a favicon, and RSS autodiscovery — and
mirrors the markup and styles of the dynamic pages so the reader experience is
identical.

Off-topic story pages (no AI/platform signal, not a release/paper/research item
and not part of a storyline; see ``is_on_topic``) — and thin pages that nothing
on the site cites (see ``cited_stories`` and ``STORY_INDEX_MIN_WORDS``) — are
still rendered so shared links resolve, but get ``robots=noindex,follow`` and
are kept out of the sitemap. A summary
that merely echoes the title is treated as no content (it would render the
title twice), and the meta/OG description falls back to a synthesized line
rather than repeating the headline.

Story bodies prefer the concise ``summary_1line`` produced by ranking; raw RSS
summaries are capped fallbacks, not flattened article bodies.

Stale pages whose recap/story/storyline JSON no longer exists are pruned.

Stdlib only, like the rest of the recap tooling — except the optional Pillow
dependency inside ``og_cards.py``, which degrades to the committed/default
share cards when absent (Vercel builds and agent routines run without it).
Run after rebuilding the recap indexes (build_daily_index.py /
build_weekly_index.py do this automatically):

    python pipeline/render_static_pages.py [--base-url https://example.com]
"""

from __future__ import annotations

import argparse
import copy
import functools
import hashlib
import json
import math
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from html import escape, unescape
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import og_cards  # noqa: E402
import recap_fields  # noqa: E402
import brief_archive  # noqa: E402
import community  # noqa: E402
import i18n_fields  # noqa: E402
import home_sections  # noqa: E402
import whats_new  # noqa: E402
import locales  # noqa: E402
import llms_txt  # noqa: E402
import mechanical_why  # noqa: E402
import page_seeds  # noqa: E402
import render_home  # noqa: E402
import site_chrome  # noqa: E402
import source_labels  # noqa: E402
from build_wiki import AREA_LABELS  # noqa: E402
from build_storylines import is_narrated, is_rejected  # noqa: E402
from story_store import load_store, parse_dt, story_sid  # noqa: E402
import topic_links  # noqa: E402
import watch as watch_entities  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DAILY_DIR = ROOT / "data" / "daily"
WEEKLY_DIR = ROOT / "data" / "weekly"
PLAYBOOK_DIR = ROOT / "data" / "playbook"
STORYLINES_DIR = ROOT / "data" / "storylines"
WIKI_DIR = ROOT / "data" / "wiki"
FOUNDATIONS_DIR = ROOT / "data" / "foundations"
I18N_DIR = ROOT / "data" / "i18n"
WEB_DIR = ROOT / "web"

DEFAULT_BASE_URL = os.environ.get("SITE_BASE_URL", "https://www.llm-digest.com")
SITE_NAME = "LLM Digest"
SITE_CHROME_ASSET_VERSION = site_chrome.ASSET_VERSION
# Branded social card + publisher logo, generated by scripts/make_og_assets.py.
# The ?v= token is the card's content hash: unfurlers (KakaoTalk, Slack, X,
# LinkedIn) cache og:image by URL, so a redrawn card under the same URL keeps
# showing the old image. Bump it whenever og-default.png changes
# (make_og_assets.py prints the new value).
DEFAULT_OG_IMAGE = "/og-default.png?v=5def1f03"
LOGO_PATH = "/logo.png"

DATE_FILE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.json$")
WEEK_FILE_RE = re.compile(r"^\d{4}-W\d{2}\.json$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
WEEK_RE = re.compile(r"^\d{4}-W\d{2}$")
DATE_HTML_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\.html$")
WEEK_HTML_RE = re.compile(r"^\d{4}-W\d{2}\.html$")
SID_HTML_RE = re.compile(r"^[0-9a-f]{16}\.html$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}$")
SLUG_HTML_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,80}\.html$")

EARLIER_STORIES_MAX = 4
STORY_BRIEF_MAX_CHARS = 320
# A story no page of the site cites is indexed only with this much text of its own.
STORY_INDEX_MIN_WORDS = 50

# Topical-authority gate: the feed lets through occasional off-topic posts from
# otherwise-relevant sources (e.g. a frontier lab's consumer/PR announcement).
# Giving those a thin, indexable permalink dilutes our "AI platform engineer"
# topical authority, so they get robots=noindex,follow (link equity still flows
# to related stories) and are kept out of the sitemap. A story is on-topic when
# any AI/platform term appears in its title/summary, OR it is a release/paper/
# research item, OR it belongs to a storyline — conservative by design so we
# only suppress obvious noise. Keep AI_TERMS roughly in sync with
# config/profile.yaml `platform_keywords`.
AI_TERMS = frozenset(
    {
        "ai", "a.i.", "llm", "llms", "gpt", "claude", "gemini", "llama", "mistral",
        "model", "models", "agent", "agents", "agentic", "ml", "neural", "transformer",
        "transformers", "diffusion", "embedding", "embeddings", "rag", "fine-tune",
        "fine-tuning", "finetuning", "inference", "training", "pretraining", "prompt",
        "prompting", "token", "tokens", "context window", "mcp", "openai", "anthropic",
        "deepmind", "hugging face", "huggingface", "vllm", "tensor", "gpu", "cuda",
        # config/profile.yaml platform_keywords
        "serving", "latency", "throughput", "quantization", "eval", "evals",
        "observability", "orchestration", "kubernetes", "triton", "tgi", "benchmark",
        "context", "knowledge", "memory", "retrieval", "interoperab", "tool use",
    }
)
ON_TOPIC_TYPES = frozenset({"release", "paper", "research"})

# Friendly publisher names for the contentless-story framing line (the story
# record only carries the internal source id). Falls back to the source domain.
SOURCE_LABELS = {
    "anthropic_newsroom": "Anthropic",
    "anthropic_research": "Anthropic Research",
    "anthropic_engineering": "Anthropic Engineering",
    "claude_blog": "the Claude blog",
    "huggingface_blog": "the Hugging Face blog",
    "langchain_blog": "the LangChain blog",
    "google_ai_blog": "the Google AI blog",
    "google_deepmind_blog": "the Google DeepMind blog",
    "openai_blog": "the OpenAI blog",
}


def source_label(rec: dict, url: str) -> str:
    """Human-readable publisher name for a story, for prose framing."""
    src = str(rec.get("source") or "")
    return SOURCE_LABELS.get(src) or source_domain(url)


_NEWS_GOOGLE_HOST_RE = re.compile(r"^news\.google(?:\.[a-z]{2,}){1,3}$")

_GNEWS_SITE_TAIL_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9 .'-]*\.(?:com|net|org|io|co|ai|news|dev|us|uk)$",
    re.IGNORECASE,
)


def item_publisher_label(item: dict) -> str:
    """Real outlet captured by the collector from Google News <source>."""
    return squeeze(item.get("publisher_name")) or squeeze(item.get("publisher_domain"))


def gnews_source_badge_label(item: dict) -> str:
    """Badge label for an aggregated item: prefer the captured outlet, then
    the friendly feed name; never expose news.google.com as a publisher."""
    return source_labels.item_source_name(item)


def seed_source_label(item: dict, url: str) -> str:
    """Byline for crawler-visible feed-seed cards: prefer the captured Google
    News outlet; aggregated items whose URL is news.google.* show the friendly
    feed name instead of the aggregator domain."""
    pub = item_publisher_label(item)
    if pub:
        return pub
    dom = source_domain(url)
    if _NEWS_GOOGLE_HOST_RE.match(dom):
        return source_labels.source_names().get(str(item.get("source") or ""), dom)
    return dom


def _trim_gnews_site_tail(title: str) -> str:
    """Conservative historical fallback for Google News debris titles.

    New items are stripped at collect time against the real publisher name;
    old snapshots only leave 'Title - Outlet' tails, which may be stripped here
    when the tail reads like a site name ending in a known TLD (max 3 words).
    Mirrors trimGnewsSiteTail in web/index.html."""
    for sep in (" - ", " | "):
        idx = title.rfind(sep)
        if idx <= 0:
            continue
        tail = title[idx + len(sep):].strip()
        if not tail or len(tail.split()) > 3:
            continue
        if not _GNEWS_SITE_TAIL_RE.search(tail):
            continue
        return title[:idx].strip()
    return title

# Same look as web/daily.html / web/weekly.html so static and dynamic pages
# are indistinguishable to readers. Keep in sync when restyling those shells.
PAGE_CSS = """\
    html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; overflow-x: clip; }
    body { margin: 0; line-height: calc(1.5 + var(--lead, 0)); overflow-x: clip; background: var(--bg); color: var(--fg); }
    *, *::before, *::after { box-sizing: border-box; }
    button, input, select, textarea { color: inherit; background: var(--card); border-color: var(--border); }
    a { color: var(--link); }
    code {
      font-family: var(--font-code); font-size: 0.85em;
      padding: 0.12rem 0.3rem; background: var(--brief-wash, var(--card));
      border: 1px solid var(--border); border-radius: 4px; color: var(--fg); }
    main { width: 100%; max-width: 860px; margin: 1rem auto; padding: 0 0.9rem 3rem; overflow-x: clip; }
    header { margin-bottom: 1rem; }
    .topbar { display: flex; align-items: center; justify-content: space-between; gap: 0.75rem; }
    .topbar h1 { margin: 0; font-size: 1.5rem; line-height: calc(1.2 + var(--lead, 0)); overflow-wrap: anywhere; }
    /* Quiet instrument nav — no Oat gray fills, hairline only. */
    menu { display: flex; flex-wrap: wrap; gap: 0.45rem 0.6rem; padding: 0; margin: 0.85rem 0 0; align-items: center; }
    menu a[role="button"], .archive select, menu .menu-share {
      font-family: var(--font-mono); font-size: .75rem; letter-spacing: 0.03em;
      padding: 0.42rem 0.6rem; min-height: 34px; display: inline-flex; align-items: center;
      border: 1px solid var(--border); border-radius: var(--radius-control); background: transparent; color: var(--fg);
      text-decoration: none; cursor: pointer; transition: border-color 0.12s ease, color 0.12s ease; }
    menu a[role="button"]:hover, .archive select:hover, menu .menu-share:hover {
      border-color: var(--accent); color: var(--accent); background: transparent; text-decoration: none; }
    menu .menu-share.copied { color: var(--muted); border-color: var(--border); cursor: default; }
    .archive { margin-left: auto; display: flex; align-items: center; gap: 0.45rem;
      font-family: var(--font-mono); font-size: .8125rem; letter-spacing: 0;
      text-transform: none; color: var(--muted); }
    .archive select { text-transform: none; letter-spacing: 0.02em; }
    .muted { color: var(--muted); }
    .recap-title { font-size: 1.7rem; margin: 1.2rem 0 0.2rem; line-height: calc(1.25 + var(--lead, 0)); }
    .recap-range { color: var(--muted); margin: 0 0 1rem; font-size: 1rem; }
    .intro { font-size: 1.05rem; background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 1rem 1.1rem; margin: 0 0 1.5rem; }
    .intro p { margin: 0 0 0.75rem; }
    .intro p:last-child { margin-bottom: 0; }
    .tldr { margin: 0 0 1rem; padding: 0 0 0.9rem; border-bottom: 1px solid var(--border); }
    .tldr-label { text-transform: none; letter-spacing: 0; font-size: .8125rem;
      font-weight: 600; color: var(--muted); margin: 0 0 0.55rem; }
    .tldr ul { margin: 0; padding-left: 1.15rem; display: flex; flex-direction: column; gap: 0.4rem; }
    .tldr li { font-size: 1rem; line-height: calc(1.45 + var(--lead, 0)); }
    .toc { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0 0 1.5rem; }
    .toc a { font-size: .9375rem; padding: 0.3rem 0.7rem; border: 1px solid var(--border);
      border-radius: 999px; text-decoration: none; }
    .toc a:hover { border-color: var(--accent); }
    .cat { margin: 0 0 2rem; scroll-margin-top: 1rem; }
    .cat h2 { font-size: 1.25rem; margin: 0 0 0.25rem; display: flex; align-items: baseline; gap: 0.5rem; }
    .cat h2 .count { font-size: .875rem; color: var(--muted); font-weight: 400;
      white-space: nowrap; flex-shrink: 0; }
    .cat-summary { color: var(--fg); opacity: 0.9; margin: 0 0 0.9rem; }
    .articles { display: flex; flex-direction: column; gap: 0.7rem; }
    article { border: 1px solid var(--border); border-radius: 10px; padding: 0.8rem 0.9rem; background: var(--card); }
    article h3 { margin: 0 0 0.3rem; font-size: 1.02rem; line-height: calc(1.35 + var(--lead, 0)); }
    article h3 a { text-decoration: none; }
    article h3 a:hover { text-decoration: underline; }
    .art-meta { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; margin-bottom: 0.3rem; }
    .badge { font-size: .75rem; padding: 0.1rem 0.5rem; font-weight: 500;
      border: 1px solid color-mix(in srgb, var(--accent) 35%, transparent);
      border-radius: 999px; color: var(--accent);
      background: color-mix(in srgb, var(--accent) 14%, var(--card)); white-space: nowrap; }
    .art-summary { margin: 0.1rem 0 0; font-size: 1rem; }
    .art-brief { margin:.45rem 0 0; border:0; border-radius:0; overflow:visible; } .art-brief > summary { display:inline-flex; justify-content:flex-start; gap:.25rem; padding:.1rem 0; border:0; font-size:.8125rem; font-weight:600; color:var(--accent); } @media (pointer: coarse) { .art-brief > summary { border-block:10px solid transparent; margin-block:-10px; background-clip:padding-box; } } .art-brief > summary:hover { background:none; text-decoration:underline; text-underline-offset:3px; } .art-brief[open] > summary { border-bottom:0; } .art-brief > summary::after { width:.85em; height:.85em; } .art-brief > p { margin:.45rem 0 0; padding:.6rem .85rem; border-left:2px solid var(--accent); border-radius:0 8px 8px 0; background:color-mix(in srgb, var(--fg) 4%, transparent); font-size:.9375rem; line-height:1.7; color:var(--fg); }
    /* .archive styled in header menu styles above */
    /* Finish-point email CTA: the square, accent-ruled wash of the /subscribe
       panel (no rounded card). Daily/weekly pages tint it with their own wash. */
    .subscribe-cta { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 0.75rem; margin: 1.75rem 0 0; padding: 1.1rem 1.2rem; border: 0;
      border: 1px solid var(--border); border-radius: 12px;
      background: var(--brief-wash, var(--sl-wash, color-mix(in srgb, var(--accent) 9%, var(--bg)))); }
    .subscribe-cta p { margin: 0; }
    .subscribe-cta p strong { font-family: var(--font-display);
      font-size: 1.3rem; line-height: calc(1.25 + var(--lead, 0)); letter-spacing: calc(-0.01em * var(--tight, 1)); }
    .subscribe-cta p .muted { font-size: .9375rem; }
    .subscribe-cta a { white-space: nowrap; text-decoration: none; font-weight: 600; }
    .story-title a { text-decoration: none; color: inherit; }
    .story-title a:hover { text-decoration: underline; }
    .story-lead { display: grid; grid-template-columns: minmax(0, 1fr) 160px;
      gap: 1rem; align-items: center; background: var(--card); border: 1px solid var(--border);
      border-radius: 12px; padding: 1rem 1.1rem; margin: 0 0 1.2rem; }
    .story-lead p { margin: 0; }
    .story-img { width: 160px; height: 112px; object-fit: cover;
      border-radius: 9px; border: 1px solid var(--border); }
    .story-summary { font-size: 1.02rem; line-height: calc(1.55 + var(--lead, 0)); margin: 0; }
    .story-framing { font-size: 1.02rem; margin: 0 0 1.2rem; }
    .chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin: 0 0 1.2rem; clear: both; }
    .story-actions { display: flex; flex-wrap: wrap; gap: 0.6rem; margin: 0 0 1.6rem; clear: both; }
    .story-actions a, .story-actions button { font-family: inherit; font-size: .9375rem;
      min-height: 44px; padding: 0.45rem 0.95rem; display: inline-flex; align-items: center;
      border: 1px solid var(--border); border-radius: 10px; text-decoration: none;
      background: var(--card); color: var(--fg); cursor: pointer; }
    .story-actions a.primary, .story-actions button.primary { border-color: var(--accent);
      color: var(--accent); background: color-mix(in srgb, var(--accent) 12%, var(--card)); }
    .story-actions a:hover, .story-actions button:hover { border-color: var(--accent); }
    .story-actions button[aria-pressed="true"] { border-color: var(--accent);
      background: color-mix(in srgb, var(--accent) 22%, var(--card)); color: var(--accent); }
    @media (max-width: 560px) {
      .story-lead { grid-template-columns: 1fr; }
      .story-img { width: 100%; height: auto; max-height: 220px; }
      menu {
        flex-wrap: nowrap;
        overflow-x: auto;
        -webkit-overflow-scrolling: touch;
        scrollbar-width: none;
        padding-bottom: 0.35rem;
        -webkit-mask-image: linear-gradient(to right, black 85%, transparent 100%);
        mask-image: linear-gradient(to right, black 85%, transparent 100%);
      }
      menu::-webkit-scrollbar {
        display: none;
      }
      menu a {
        white-space: nowrap;
        flex-shrink: 0;
      }
      .archive {
        flex-shrink: 0;
        margin-left: 1rem;
        width: auto !important;
      }
      .archive select {
        width: auto !important;
        max-width: none !important;
      }
    }
    .covered { margin: 0 0 1.6rem; }
    .covered ul { margin: 0.4rem 0 0; padding-left: 1.15rem; }
    .covered li { margin: 0.25rem 0; font-size: 1rem; }
"""

ICON_PREV = '<span class="ico ico-chevron-left" aria-hidden="true"></span>'
ICON_NEXT = '<span class="ico ico-chevron-right" aria-hidden="true"></span>'

THEME_BOOT_JS = """\
    (function () {
      var t = localStorage.getItem('theme') || (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
      document.documentElement.setAttribute('data-theme', t);
    })();
"""

PAGE_JS = """\
    (function () {
      function applyTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        localStorage.setItem('theme', theme);
      }
      var btn = document.getElementById('themeToggle');
      if (btn) {
        applyTheme(document.documentElement.getAttribute('data-theme') || 'light');
        btn.addEventListener('click', function () {
          var now = document.documentElement.getAttribute('data-theme') || 'light';
          applyTheme(now === 'dark' ? 'light' : 'dark');
        });
      }
      var sel = document.getElementById('archive');
      if (sel) {
        sel.addEventListener('change', function () { window.location.href = sel.value; });
        // Back restores the edition the reader picked to leave; name this page's again.
        window.addEventListener('pageshow', function () {
          for (var i = 0; i < sel.options.length; i++) {
            if (sel.options[i].defaultSelected) { sel.selectedIndex = i; return; }
          }
        });
      }

      // Share this page: native share sheet when available, clipboard fallback.
      // The canonical URL is the durable landing target, so shares keep working.
      var share = document.querySelector('.menu-share');
      if (share) {
        share.addEventListener('click', function () {
          var url = share.getAttribute('data-share-url') || location.href;
          var title = share.getAttribute('data-share-title') || document.title;
          if (navigator.share) {
            navigator.share({ title: title, url: url }).catch(function () {});
            return;
          }
          var done = function () {
            var label = share.textContent;
            share.textContent = '✓ ' + share.getAttribute('data-copied-label');
            share.classList.add('copied');
            setTimeout(function () { share.textContent = label; share.classList.remove('copied'); }, 2000);
          };
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(url).then(done, function () {});
          }
        });
      }
    })();
"""

# "New updates" nav indicators for generated pages — same shared script as the
# hand-edited shells (see docs/product-specs/nav-update-indicators.md).
NAV_UPDATES_TAG = '<script src="/nav-updates.js?v=20261225-menu" defer></script>'
POSTHOG_CLIENT_ASSET_VERSION = "20261209-mascot"
POSTHOG_CLIENT_TAG = f'<script defer src="/posthog-client.js?v={POSTHOG_CLIENT_ASSET_VERSION}"></script>'
# Follow button for static storyline pages. Mirrors the localStorage contract
# in web/storyline.html (FOLLOWS_KEY ai_feed_storyline_follows_v1) so a follow
# made on a static page is recognized by the dynamic /storylines list and vice
# versa.
STORYLINE_FOLLOW_JS = """\
    (function () {
      var KEY = 'ai_feed_storyline_follows_v1';
      var btn = document.getElementById('followBtn');
      if (!btn) return;
      function load() { try { return JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { return {}; } }
      function save(f) { try { localStorage.setItem(KEY, JSON.stringify(f)); } catch (e) {} }
      var slug = btn.dataset.slug, lu = btn.dataset.lastUpdated || '';
      function paint() {
        var on = !!load()[slug];
        btn.setAttribute('aria-pressed', on ? 'true' : 'false');
        btn.textContent = on ? '\\u2713 Following' : '+ Follow this story';
        var hint = document.getElementById('followHint');
        if (hint) hint.textContent = on
          ? 'Following in this browser. New updates will appear on the Today page.'
          : 'Follow in this browser to see new updates on the Today page.';
      }
      paint();
      btn.addEventListener('click', function () {
        var f = load();
        if (f[slug]) { delete f[slug]; }
        else { f[slug] = { followed_at: new Date().toISOString(), seen_updated: lu }; }
        save(f);
        paint();
      });
    })();
"""

# Arc view for /storyline/<slug>. Theme-aware (uses the page's CSS variables;
# tone colors are semantic mid-tones that read on both light and dark). Scoped
# under .sl so it never leaks into recap/story pages. See render_storyline_body.
STORYLINE_ARC_CSS = """\
    /* Storyline pages borrow from an operations trace: broadsheet paper,
       condensed display type, and one continuous state/evidence signal. */
    :root, html[data-theme="light"]{
      --t-launch:#18794e; --t-rising:#5f6b7a; --t-turn:#b83c34;
      --t-now:#9a5b00; --t-resolved:#2457d6; --t-neutral:#a8b1bf;
    }
    html[data-theme="dark"]{
      --t-launch:#54b886; --t-rising:#9aa6b6; --t-turn:#ef756d;
      --t-now:#e0ad4e; --t-resolved:#7ca0ff; --t-neutral:#596575;
    }
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    .sl-hero { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:end;
      gap:1.25rem 2rem; margin:2.2rem 0 0.55rem; }
    .sl-hero-copy { min-width:0; }
    .sl-hero-kicker { margin:0 0 0.25rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none;
      color:var(--accent); }
    .sl-hero .recap-title { margin:0; font-family:var(--font-display);
      font-size:var(--title-size); font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); }
    .sl-hero #followBtn { font-family:inherit; font-size:.875rem; font-weight:600; min-height:44px;
      padding:0.55rem 0.9rem; border-radius:3px; cursor:pointer; color:var(--accent);
      background:transparent; border:1px solid color-mix(in srgb,var(--accent) 55%,var(--border)); }
    .sl-hero #followBtn:hover { background:color-mix(in srgb,var(--accent) 8%,var(--card)); }
    .sl-hero #followBtn[aria-pressed="true"] { background:var(--sl-wash); }
    .sl-follow-hint { grid-column:1 / -1; margin:0.15rem 0 0; font-size:.8125rem; color:var(--muted); }
    .sl-follow-email { grid-column:1 / -1; margin:0.35rem 0 0; }
    .sl-follow-email .subscribe-inline { margin:0; }
    .sl-follow-email { max-width:32rem; padding-top:0.85rem; border-top:1px solid var(--border); }
    .sl-follow-email.follow-email-done { font-family:var(--font-mono);
      font-size:.75rem; letter-spacing:0.04em; color:var(--muted); }
    .sl-command { margin:1.4rem 0 0; }
    .sl-status { position:relative; padding:0.78rem 0.9rem 0.78rem 1.1rem; margin:0;
      border:0; border-top:1px solid var(--border); border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); background:transparent; }
    .sl-status::before { content:""; position:absolute; left:0; top:0.75rem; bottom:0.75rem;
      width:3px; background:var(--t-rising); }
    .sl-status.tone-turn::before, .sl-status.tone-alert::before { background:var(--t-turn); }
    .sl-status.tone-now::before { background:var(--t-now); }
    .sl-status.tone-launch::before, .sl-status.tone-resolved::before { background:var(--t-launch); }
    .sl-status-head { display:flex; align-items:center; gap:0.55rem; flex-wrap:wrap; margin:0; }
    .sl-dot { width:9px; height:9px; border-radius:50%; background:var(--t-now); flex:none; }
    .sl-status.tone-turn .sl-dot, .sl-status.tone-alert .sl-dot, .sl-status.tone-now .sl-dot { animation:slPulse 2.4s infinite; }
    .sl-status.tone-turn .sl-dot, .sl-status.tone-alert .sl-dot { background:var(--t-turn); }
    .sl-status.tone-launch .sl-dot, .sl-status.tone-resolved .sl-dot { background:var(--t-launch); }
    @keyframes slPulse { 0%,100%{box-shadow:0 0 0 0 color-mix(in srgb,var(--t-now) 55%,transparent);} 70%{box-shadow:0 0 0 5px transparent;} }
    .sl-status-label { font-family:var(--font-mono); font-size: .8125rem;
      letter-spacing: 0; text-transform: none; color:var(--muted); margin-right:0.25rem; }
    .sl-state { font-family:var(--font-mono); font-size: .8125rem; letter-spacing: 0;
      text-transform: none; font-weight:700; color:var(--t-now); }
    .sl-status.tone-turn .sl-state, .sl-status.tone-alert .sl-state { color:var(--t-turn); }
    .sl-status.tone-launch .sl-state, .sl-status.tone-resolved .sl-state { color:var(--t-launch); }
    .sl-status-meta { font-size:.8125rem; color:var(--muted); }
    .sl-status-detail { margin:0.55rem 0 0; max-width:54rem; font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); }
    .sl-delta-grid { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(16rem,.8fr);
      gap:0; align-items:stretch; border-bottom:1px solid var(--border); }
    .sl-latest { margin:0; padding:1.6rem 2.25rem 1.7rem 0;
      border:0; background:transparent; }
    .sl-latest-head { display:flex; align-items:center; gap:0.45rem; margin:0 0 0.45rem; }
    .sl-latest-dot { width:7px; height:7px; border-radius:50%; flex:none; background:var(--accent); }
    .sl-latest .sl-watch-label { color:var(--muted); margin:0; }
    .sl-latest > p:last-child { margin:0; max-width:44rem; font-size:1.14rem; line-height:calc(1.62 + var(--lead, 0));
      letter-spacing:calc(-0.01em * var(--tight, 1)); }
    .sl-builder-take { margin:0; padding:1.45rem 1.35rem 1.55rem;
      border:0; border-left:1px solid color-mix(in srgb,var(--accent) 35%,var(--border));
      border-radius: var(--radius-control); background:var(--sl-wash); line-height:calc(1.55 + var(--lead, 0)); }
    .sl-builder-label { margin:0 0 0.55rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none;
      color:var(--label); }
    .sl-builder-take > p:last-child { margin:0; color:var(--sl-ink); font-size:.9375rem; line-height:calc(1.6 + var(--lead, 0)); }
    .sl-background { margin:0 0 2rem; padding:0; border:0;
      border-bottom:1px solid var(--border); border-radius: var(--radius-control); background:transparent; box-shadow:none; }
    .sl-background > summary { cursor:pointer; min-height:50px; display:flex; align-items:center;
      gap:0.75rem; margin:0; padding:0.9rem 0; border:0; border-radius: var(--radius-control);
      color:var(--fg); background:transparent; box-shadow:none; list-style:none; }
    .sl-background > summary::-webkit-details-marker { display:none; }
    .sl-background > summary::marker { content:""; }
    .sl-background > summary::after { content:""; display:block; width:7px; height:7px;
      margin-left:auto; margin-right:0.2rem; border:0; border-right:1.5px solid var(--muted);
      border-bottom:1.5px solid var(--muted); background:none; transform:rotate(45deg);
      transition:transform .15s ease; }
    .sl-background[open] > summary::after { transform:rotate(225deg); }
    .sl-background > summary:hover, .sl-background > summary:focus,
    .sl-background > summary:active { color:var(--fg); background:transparent; box-shadow:none; }
    .sl-background-label { font-family:var(--font-mono); font-size: .8125rem;
      letter-spacing: 0; text-transform: none; color:var(--muted); }
    .sl-background-title { font-size:.9375rem; font-weight:600; }
    .sl-background-body { padding:0 0 1.2rem; max-width:46rem; }
    .sl-background p { margin:0; color:color-mix(in srgb,var(--fg) 82%,var(--muted));
      font-size:1rem; line-height:calc(1.65 + var(--lead, 0)); }
    /* Oat styles ARIA tabs and details globally. Reset those presentation
       defaults here so adding correct semantics cannot reshape the Arc UI. */
    .sl-tabs[role="tablist"] { display:flex; align-items:center; gap:1.2rem;
      border:0; border-bottom:1px solid var(--border); border-radius: var(--radius-control);
      margin:0 0 1.65rem; padding:0; background:transparent; box-shadow:none; }
    .sl-tab { font:inherit; font-size:.875rem; font-weight:600; color:var(--muted);
      display:inline-flex; align-items:center; gap:0; width:auto; background:none;
      border:0; border-bottom:2px solid transparent; border-radius: var(--radius-control);
      margin:0; padding:0.65rem 0; min-height:44px; cursor:pointer; box-shadow:none; }
    .sl-tab.is-active { color:var(--fg); border-bottom-color:var(--accent); }
    .sl-tab-note { margin-left:auto; font-family:var(--font-mono);
      font-size:.75rem; letter-spacing:.04em; color:var(--muted); padding-bottom:0.6rem; }
    [role="tabpanel"][data-sl-view] { padding:0; margin:0; border:0; background:transparent; }
    .sl-rail-label, .sl-watch-label { font-family:var(--font-mono); font-size: .8125rem;
      letter-spacing: 0; text-transform: none; color:var(--muted); margin:0 0 0.5rem; }
    .sl-rail { display:flex; gap:2px; height:11px; border-radius:6px; overflow:hidden; margin:0 0 0.4rem; }
    .sl-rail-seg { flex:1; min-width:8px; border-radius:3px; }
    .sl-rail-ends { display:flex; justify-content:space-between; font-family:var(--font-mono);
      font-size:.75rem; color:var(--muted); margin:0 0 1.8rem; }
    .tone-launch-bg{background:var(--t-launch);} .tone-rising-bg{background:var(--t-rising);}
    .tone-turn-bg{background:var(--t-turn);} .tone-now-bg{background:var(--t-now);}
    .tone-resolved-bg{background:var(--t-resolved);} .tone-neutral-bg{background:var(--t-neutral);}
    .tone-alert-bg{background:var(--t-turn);}
    .tone-launch-fg{color:var(--t-launch);} .tone-rising-fg{color:var(--t-rising);}
    .tone-turn-fg{color:var(--t-turn);} .tone-now-fg{color:var(--t-now);}
    .tone-resolved-fg{color:var(--t-resolved);} .tone-neutral-fg{color:var(--muted);}
    .tone-alert-fg{color:var(--t-turn);}
    .sl-track { display:flex; gap:4px; height:8px; overflow:hidden; margin:0 0 0.65rem; }
    .sl-track-seg { border-radius:1px; }
    .sl-track-ends { display:flex; justify-content:space-between; font-family:var(--font-mono);
      font-size:.75rem; margin:0 0 2.4rem; }
    .sl-track-legend { display:grid; gap:0.35rem; margin:0 0 1.9rem; padding:0; list-style:none;
      font-family:var(--font-mono); font-size:.75rem; }
    .sl-track-legend li { display:flex; align-items:flex-start; gap:0.45rem; color:var(--muted); }
    .sl-track-key { width:9px; height:9px; border-radius:50%; flex:none; margin-top:0.22rem; }
    .sl-spine { position:relative; padding-left:2.3rem; }
    .sl-spine::before { content:""; position:absolute; left:7px; top:7px; bottom:8px; width:1px;
      background:linear-gradient(to bottom,var(--t-launch),var(--t-turn) 52%,var(--t-now)); opacity:.65; }
    .sl-beat { position:relative; margin:0 0 1.75rem; padding:0; border:0;
      border-radius: var(--radius-control); background:transparent; box-shadow:none; }
    .sl-beat > summary { display:block; list-style:none; cursor:pointer; margin:0;
      padding:0; border:0; border-radius: var(--radius-control); background:transparent; box-shadow:none; }
    .sl-beat > summary:hover, .sl-beat > summary:focus,
    .sl-beat > summary:active { background:transparent; color:inherit; box-shadow:none; }
    .sl-beat > summary::-webkit-details-marker { display:none; }
    .sl-node { position:absolute; left:-2.04rem; top:3px; width:15px; height:15px; border-radius:2px;
      background:var(--bg); border:2px solid var(--t-neutral); }
    .sl-beat.tone-launch .sl-node{border-color:var(--t-launch);}
    .sl-beat.tone-rising .sl-node{border-color:var(--t-rising);}
    .sl-beat.tone-now .sl-node{border-color:var(--t-now);}
    .sl-beat.tone-resolved .sl-node{border-color:var(--t-resolved);}
    .sl-beat.tone-alert .sl-node{border-color:var(--t-turn);}
    .sl-beat.tone-turn .sl-node{ left:-2.12rem; top:0; width:21px; height:21px; border-width:3px;
      border-color:var(--t-turn); transform:rotate(45deg);
      box-shadow:0 0 0 5px color-mix(in srgb,var(--t-turn) 12%,transparent); }
    .sl-kicker { font-family:var(--font-mono); font-size:.75rem;
      letter-spacing:.035em; color:var(--muted); margin:0 0 0.25rem; }
    .sl-beat.tone-launch .sl-kicker{color:var(--t-launch);} .sl-beat.tone-now .sl-kicker{color:var(--t-now);}
    .sl-beat.tone-alert .sl-kicker{color:var(--t-turn);}
    .sl-beat.tone-turn .sl-kicker{color:var(--t-turn); font-weight:700;}
    .sl-beat-title { max-width:44rem; font-family:var(--font-display);
      font-size:1.16rem; font-weight:650; letter-spacing:calc(-0.015em * var(--tight, 1)); line-height:calc(1.3 + var(--lead, 0)); }
    .sl-beat.tone-turn .sl-beat-title { font-size:1.28rem; font-weight:700; }
    .sl-beat-sum { font-size:.9375rem; color:var(--fg); opacity:0.82; margin-top:0.35rem; line-height:calc(1.5 + var(--lead, 0)); }
    .sl-ok { color:var(--t-launch); }
    .sl-show { font-size:.8125rem; color:var(--muted); margin-top:0.4rem; }
    .sl-show-link { color:var(--accent); }
    .sl-cards { display:flex; flex-direction:column; gap:0.6rem; margin-top:0.8rem; }
    .sl-card.sl-card-turn { border-color:color-mix(in srgb,var(--t-turn) 45%,var(--border));
      background:color-mix(in srgb,var(--t-turn) 7%,var(--card)); }
    .sl-card h3 a { color:var(--accent); }
    .sl-watch { border:0; border-top:1px solid var(--border); border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); padding:1.25rem 0 1.4rem; margin:2.4rem 0 0; }
    .sl-watch ul { margin:0; padding-left:1.1rem; display:flex; flex-direction:column; gap:0.5rem; }
    .sl-watch li { font-size:1rem; line-height:calc(1.45 + var(--lead, 0)); }
    .sl-watch li::marker { color:var(--t-now); }
    .sl-take { margin-top:0.9rem; padding-top:0.85rem; border-top:1px solid var(--border); font-size:.9375rem; line-height:calc(1.55 + var(--lead, 0)); }
    .sl-agents { border:0; border-bottom:1px solid var(--border); border-radius: var(--radius-control);
      padding:0.8rem 0; margin:1rem 0 0; }
    .sl-agents > summary { cursor:pointer; min-height:32px; display:flex; align-items:center; margin:0; }
    .sl-agents > summary:hover, .sl-agents > summary:focus,
    .sl-agents > summary:active { background:transparent; color:var(--muted); box-shadow:none; }
    .sl-agents[open] > summary { margin-bottom:0.7rem; }
    .sl-agent-row { display:flex; gap:1.4rem; flex-wrap:wrap; font-family:var(--font-mono); font-size:.8125rem; color:var(--muted); }
    .sl-agent-row b { font-weight:600; }
    .sl-agent-row .a-scout, .sl-agent-row .a-editor { color:var(--accent); }
    .sl-agent-row .a-check { color:var(--t-launch); }
    .sl-agent-row .a-watch { color:var(--t-now); }
    .sl-note { margin-top:1.6rem; font-size:.875rem; line-height:calc(1.6 + var(--lead, 0)); color:var(--muted); }
    [data-sl-view][hidden] { display:none; }
    .sl-tab:focus-visible, .sl-hero #followBtn:focus-visible, .sl-background > summary:focus-visible,
    .sl-beat > summary:focus-visible { outline:3px solid color-mix(in srgb,var(--accent) 55%,transparent);
      outline-offset:3px; border-radius:6px; }
    .sl-background > summary:focus-visible { outline:0;
      box-shadow:inset 2px 0 0 color-mix(in srgb,var(--accent) 55%,transparent); }
    @media (max-width:560px) {
      main { padding-left:1rem; padding-right:1rem; }
      .sl-hero { grid-template-columns:1fr; align-items:flex-start; margin-top:1.6rem; }
      .sl-hero .recap-title { width:100%; }
      .sl-hero #followBtn { width:100%; justify-content:center; }
      .sl-follow-hint { grid-column:1; }
      .sl-follow-email { grid-column:1; }
      .sl-delta-grid { grid-template-columns:1fr; }
      .sl-latest { padding:1.35rem 0 1.45rem; }
      .sl-latest > p:last-child { font-size:1.04rem; }
      .sl-builder-take { border-left:0; border-top:1px solid color-mix(in srgb,var(--accent) 35%,var(--border));
        padding:1.1rem 1rem 1.2rem; }
      .sl-tabs { gap:1rem; flex-wrap:wrap; }
      .sl-tab-note { width:100%; order:3; margin:-0.65rem 0 0; padding-bottom:0.65rem; }
      .sl-track-ends { display:none; }
      .sl-track-legend { display:grid; }
      .sl-spine { padding-left:1.85rem; }
      .sl-node { left:-1.62rem; }
      .sl-beat.tone-turn .sl-node { left:-1.7rem; }
    }
    @media (min-width:561px) {
      .sl-track-legend { display:none; }
    }
    @media (prefers-reduced-motion:reduce) {
      .sl-dot { animation:none !important; }
      .sl-background > summary::after { transition:none; }
    }
"""

# Arc/Timeline tab toggle for the storyline page (progressive enhancement — the
# Arc view is shown by default; without JS both views are simply visible).
STORYLINE_ARC_JS = """\
    (function () {
      var tabs = document.querySelectorAll('.sl-tab');
      if (!tabs.length) return;
      var views = document.querySelectorAll('[data-sl-view]');
      function show(view) {
        views.forEach(function (v) { v.hidden = v.getAttribute('data-sl-view') !== view; });
        tabs.forEach(function (t) {
          var on = t.getAttribute('data-view') === view;
          t.classList.toggle('is-active', on);
          t.setAttribute('aria-selected', on ? 'true' : 'false');
          t.setAttribute('tabindex', on ? '0' : '-1');
        });
      }
      tabs.forEach(function (t) {
        t.addEventListener('click', function () { show(t.getAttribute('data-view')); });
        t.addEventListener('keydown', function (e) {
          if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
          e.preventDefault();
          var next = e.key === 'ArrowRight' ? t.nextElementSibling : t.previousElementSibling;
          if (next && next.classList.contains('sl-tab')) { next.focus(); next.click(); }
        });
      });
      show('arc');
    })();
"""


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def squeeze(text: str) -> str:
    return " ".join(str(text or "").split())


def clip(text: str, limit: int) -> str:
    text = squeeze(text)
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut + "…"


def _strip_html_tags(text: str) -> str:
    """Collapse HTML markup to plain text for seed summaries."""
    text = re.sub(r"<[^>]+>", " ", text)
    return squeeze(text)


_RELEASE_SUMMARY_PREFIX_RE = re.compile(r"^release(?: notes)?:\s")


def _is_release_item(it: dict) -> bool:
    """Mirror ``isReleaseItem`` in api/feed.js: the Releases-tab label."""
    if not isinstance(it, dict):
        return False
    if str(it.get("llm_category") or "").strip().lower() == "release":
        return True
    if str(it.get("type") or "").strip().lower() == "release":
        return True
    raw = str(it.get("summary_1line") or it.get("summary") or "")[:2048]
    return bool(_RELEASE_SUMMARY_PREFIX_RE.match(_strip_html_tags(raw).lower()))


def _is_brief_excluded_release_item(it: dict) -> bool:
    """Mirror ``isBriefExcludedReleaseItem`` in api/feed.js.

    The default Brief is release-free. ``release_tier`` still orders the
    Releases lane, but it never makes a release Brief-eligible.
    """
    return _is_release_item(it)


_SEED_KEYWORD_STOPWORDS = re.compile(r"\b(and|or|with|to|from|that|for)\b", re.IGNORECASE)
_SEED_SEGMENT_TAIL = re.compile(r"(?:\u2026|\.{2,}|\.+)\s*$")


def _looks_like_keyword_list(text: str) -> bool:
    """Detect comma-separated tag spam (e.g. SEO keyword lists) rather than prose.

    Must stay behaviourally identical to ``looksLikeKeywordList`` in
    web/index.html - both sides classify the same summaries, and
    tests/fixtures/keyword_spam_samples.json is the shared contract asserted by
    tests/test_seed_sanitation.py and tests/test_feed_keyword_spam.mjs.
    """
    segments = [_SEED_SEGMENT_TAIL.sub("", seg).strip() for seg in text.split(",")]
    segments = [s for s in segments if s]
    if len(segments) < 6:
        return False
    avg_len = sum(len(s) for s in segments) / len(segments)
    if avg_len > 20:
        return False
    return all(
        not re.search(r"[.!?]", s) and not _SEED_KEYWORD_STOPWORDS.search(s)
        for s in segments
    )


_ECHO_VERSION_TOKEN_RE = re.compile(r"\bv?\d+(?:\.\d+)+(?:-[0-9a-z.\d]+)?\b", re.IGNORECASE)
_ECHO_RELEASE_WORD_RE = re.compile(r"\b(?:release|version)\b", re.IGNORECASE)
_GENERIC_RELEASE_NOTES_RE = re.compile(
    r"^(bug fixes|reliability improvements|maintenance( release)?|minor fixes|no release notes)\b",
    re.IGNORECASE,
)


def _normalize_echo(text: str) -> str:
    return re.sub(r"[^\w]+", " ", str(text or "").lower()).strip()


def _strip_version_tokens(text: str) -> str:
    stripped = _ECHO_VERSION_TOKEN_RE.sub(" ", str(text or ""))
    stripped = _ECHO_RELEASE_WORD_RE.sub(" ", stripped)
    return _normalize_echo(stripped)


def _echoes_title(title: str, summary: str) -> bool:
    """True when a summary adds nothing beyond the headline.

    Mirrors ``echoesTitle`` in web/index.html so the crawler-visible seed and
    the JS feed drop the same version-bump-only summaries.
    """
    if _normalize_echo(summary) == _normalize_echo(title):
        return True
    return _strip_version_tokens(summary) == ""


def _clean_release_summary(summary: str, item_type: str) -> str:
    """Remove commit debris and short placeholders from release notes only.

    Non-release summaries may be short, useful editorial sentences, so they
    must bypass the release-specific length floor unchanged apart from outer
    whitespace. Mirrors ``cleanReleaseSummary`` in ``web/index.html``.
    """
    text = str(summary or "").strip()
    if str(item_type or "").strip().lower() != "release":
        return text
    cut = min(
        (
            pos
            for pos in (text.find(marker) for marker in ("(cherry picked", "Signed-off-by:"))
            if pos != -1
        ),
        default=-1,
    )
    if cut != -1:
        text = text[:cut].strip()
    return text if len(text) >= 25 else ""


def _js_tofixed2(value: float) -> str:
    """Number.prototype.toFixed(2) parity for non-negative doubles.

    %.2f already converts the binary double correctly (so 2.445 -> '2.44',
    matching JS); it only diverges on values whose decimal expansion is an
    exact two-decimal tie in binary (0.125, 0.625, ...), where JS rounds up.
    """
    scaled = value * 100
    if scaled - math.floor(scaled) == 0.5:
        value = math.nextafter(value, math.inf)
    return f"{value:.2f}"


def _ranked_because(item: dict, code: str = locales.DEFAULT) -> str:
    """Deterministic ranking rationale for items without an editorial why.

    Mirrors ``rankedBecauseText`` in web/index.html - same components, order,
    separators, and formatting;
    tests/fixtures/ranked_because_samples.json is the shared contract asserted
    by tests/test_ranked_because.mjs and tests/test_seed_sanitation.py.
    """
    if not isinstance(item, dict):
        return ""
    why = squeeze(item.get("why_it_matters"))
    if why and not mechanical_why.is_mechanical(why):
        return ""
    ui = locales.ui(code)
    parts: list[str] = []
    topics = [str(t).strip() for t in (item.get("matched_topics") or []) if str(t or "").strip()]
    if topics:
        parts.append(ui["ranked.topics"].format(topics=" + ".join(topics[:2])))
    slot_label = ui.get(f"slot.{item.get('slot')}")
    if slot_label:
        parts.append(slot_label)
    decay_raw = item.get("time_decay_factor")
    if decay_raw is not None and str(decay_raw).strip() != "":
        try:
            decay = float(decay_raw)
        except (TypeError, ValueError):
            decay = None
        if decay is not None and math.isfinite(decay):
            parts.append(ui["ranked.fresh"].format(value=_js_tofixed2(decay)))
    score_raw = item.get("final_score")
    if score_raw is None:
        score_raw = item.get("score")
    if score_raw is not None and str(score_raw).strip() != "":
        try:
            score = float(score_raw)
        except (TypeError, ValueError):
            score = None
        if score is not None and math.isfinite(score):
            parts.append(ui["ranked.score"].format(value=_js_tofixed2(score)))
    return ui["ranked.prefix"].format(parts=" · ".join(parts)) if parts else ""


def _trim_title_suffix(title: str, source: str, url: str) -> str:
    """Drop a trailing " - Publisher" that repeats the item's own source.

    Mirrors ``trimTitleSuffix`` in web/index.html so the crawler-visible seed
    and the JS feed show the same title for the same story.
    """
    original = title.strip()
    # Same candidate set as the JS side: the raw slug, its display name, and
    # the URL host.
    names = [
        source,
        source_labels.source_name(source),
        SOURCE_LABELS.get(source, ""),
        source_domain(url),
    ]
    trimmed = original
    for name in names:
        if not name or name == "the source":
            continue
        candidate = re.sub(
            rf"\s+-\s+{re.escape(name)}\s*$", "", original, flags=re.IGNORECASE
        ).strip()
        if candidate != original:
            trimmed = candidate
            break
    if trimmed == original and _NEWS_GOOGLE_HOST_RE.match(source_domain(url)):
        trimmed = _trim_gnews_site_tail(original)
    if trimmed != original:
        return original if len(trimmed) < 15 else trimmed
    return original


def _seed_heading(
    dates: list[date], updated_at: datetime | None = None, code: str = locales.DEFAULT
) -> str:
    """Honest date-span label for the crawler-visible feed seed."""
    ui = locales.ui(code)
    heading = ui["seed.title"]
    if dates:
        lo, hi = dates[0], dates[-1]
        if lo == hi:
            span = locales.format_date(code, "edition", lo)
        elif lo.year != hi.year:
            span = f"{locales.format_date(code, 'edition', lo)} \u2013 {locales.format_date(code, 'edition', hi)}"
        else:
            span = locales.format_range(code, "edition_range", lo, hi)
        heading += f" \u00b7 {span}"
    if updated_at is not None:
        stamp = ui["seed.updated"].format(
            date=locales.format_date(code, "short", updated_at.date()), time=f"{updated_at:%H:%M}"
        )
        heading += f" \u00b7 {stamp}"
    return heading


def story_why(rec: dict) -> str:
    """Reader-facing rationale only; ranking diagnostics belong in topic chips."""
    why = squeeze(rec.get("why_it_matters"))
    return "" if mechanical_why.is_mechanical(why) else why


def story_brief(rec: dict) -> str:
    """Concise permalink copy, never a flattened full RSS/article body."""
    title_cf = squeeze(rec.get("title")).casefold()
    for candidate in (rec.get("summary_1line"), rec.get("summary")):
        brief = squeeze(candidate)
        if brief and brief.casefold() != title_cf:
            return clip(brief, STORY_BRIEF_MAX_CHARS)
    return ""


def intro_paragraphs(intro) -> list[str]:
    if isinstance(intro, list):
        return [squeeze(p) for p in intro if squeeze(p)]
    return [squeeze(p) for p in re.split(r"\n{2,}", str(intro or "")) if squeeze(p)]


def recap_description(recap: dict) -> str:
    """Meta/OG description: first highlight(s) if present, else the intro."""
    highlights = [squeeze(h) for h in recap.get("highlights") or [] if squeeze(h)]
    if highlights:
        return clip(" ".join(highlights), 250)
    paras = intro_paragraphs(recap.get("intro"))
    return clip(paras[0] if paras else "", 250)


def iso_or_none(value) -> str | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).isoformat()
    except Exception:
        return None


def fmt_long_date(day_id: str, locale: str = "en") -> str:
    """e.g. 'Wednesday, Jun 10, 2026' / '2026년 6월 10일 수요일'."""
    try:
        d = date.fromisoformat(day_id)
    except Exception:
        return str(day_id)
    return locales.format_date(locale, "long", d)


def fmt_short_date(d: date, locale: str = "en") -> str:
    """Article date badge: 'Nov 18' / '11월 18일'."""
    return locales.format_date(locale, "short", d)


# Reader-facing labels on recap pages. English pages keep the "en" strings;
# localized pages (/ko/daily, /ko/weekly) use their locale's strings so the
# page chrome matches the translated recap.
RECAP_COPY = {
    "en": {
        "h1_daily": "Daily recap",
        "h1_weekly": "Weekly recap",
        "archive_day": "Day",
        "archive_week": "Week",
        "counts": "{total} articles · {cats} categories",
        "tldr_daily": "In 30 seconds",
        "tldr_weekly": "The week in signals",
        "items": "{n} items",
        "item": "{n} item",
        "details": "Details",
        "brief": "Read the brief",
        "do_this": "Do this:",
        "topic": "Topic: {title}",
        "detailed": "Detailed",
        "scan": "Scan",
        "expand": "Expand",
        "collapse": "Collapse",
        "video_label": "Prefer to watch?",
        "video_meta": "{meta}. Loads from YouTube when you press play.",
        "video_in": "{blurb}, in {duration}",
        "video_lang": "English",
        "video_daily": ("Daily explainer video", "How today's stories work"),
        "video_weekly": ("Weekly explainer video", "How this week's stories connect"),
        "finish_daily": "You are caught up for this edition",
        "finish_weekly": "The week, resolved into patterns",
        "cta_daily": ("Want this in your inbox tomorrow?", "Get the daily brief and weekly recap.", "Get the email digest →"),
        "cta_daily_top": (
            "Get this 30-second summary by email every day",
            "The summary, then the day’s models, prices and releases. About five minutes.",
            "Email me the next one",
        ),
        "cta_weekly": ("Get next week’s recap by email.", "Plus the daily brief every day.", "Get the email digest →"),
        "weekly_kicker": "Weekly pattern report",
        "weekly_title": "{n} shifts that shaped AI this week",
        "weekly_range": "{week} · {total} articles reviewed",
        "focus_items": "{n} items",
    },
    "ko": {
        "h1_daily": "데일리 리캡",
        "h1_weekly": "위클리 리캡",
        "archive_day": "날짜",
        "archive_week": "주",
        "counts": "기사 {total}개 · 카테고리 {cats}개",
        "tldr_daily": "30초 요약",
        "tldr_weekly": "이번 주 신호",
        "items": "{n}건",
        "item": "{n}건",
        "details": "자세히",
        "brief": "요약 읽기",
        "do_this": "해볼 일:",
        "topic": "주제: {title}",
        "detailed": "전체 보기",
        "scan": "훑어보기",
        "expand": "펼치기",
        "collapse": "접기",
        "video_label": "영상으로 보기",
        "video_meta": "{meta}. 재생을 누르면 YouTube에서 불러옵니다.",
        "video_in": "{blurb} · {duration}",
        "video_lang": "영어",
        "video_daily": ("데일리 설명 영상", "오늘 소식이 어떻게 이어지는지"),
        "video_weekly": ("위클리 설명 영상", "이번 주 소식이 어떻게 연결되는지"),
        "finish_daily": "이번 호는 여기까지입니다",
        "finish_weekly": "이번 주를 패턴으로 정리했습니다",
        "cta_daily": ("내일 아침 메일로 받아보세요.", "데일리 브리프와 위클리 리캡을 보내드립니다.", "이메일로 받기 →"),
        "cta_daily_top": (
            "이 30초 요약, 매일 아침 8시에 메일로 보내드려요",
            "요약에 이어 그날 바뀐 모델·가격·릴리스까지, 약 5분.",
            "내일 것부터 받기",
        ),
        "cta_weekly": ("다음 주 리캡을 메일로 받아보세요.", "매일 아침 데일리 브리프도 함께 받을 수 있습니다.", "이메일로 받기 →"),
        "weekly_kicker": "주간 패턴 리포트",
        "weekly_title": "이번 주 AI를 움직인 흐름 {n}가지",
        "weekly_range": "{week} · 기사 {total}개 검토",
        "focus_items": "{n}건",
    },
    "ru": {
        "h1_daily": "Обзор дня",
        "h1_weekly": "Обзор недели",
        "archive_day": "День",
        "archive_week": "Неделя",
        "counts": "статей: {total} · категорий: {cats}",
        "tldr_daily": "За 30 секунд",
        "tldr_weekly": "Сигналы недели",
        "items": "материалов: {n}",
        "item": "материалов: {n}",
        "details": "Подробнее",
        "brief": "Читать кратко",
        "do_this": "Что сделать:",
        "topic": "Тема: {title}",
        "detailed": "Подробно",
        "scan": "Кратко",
        "expand": "Развернуть",
        "collapse": "Свернуть",
        "video_label": "Хотите посмотреть?",
        "video_meta": "{meta}. Загружается с YouTube после нажатия на воспроизведение.",
        "video_in": "{blurb} · {duration}",
        "video_lang": "на английском",
        "video_daily": ("Видео-разбор дня", "Как устроены сегодняшние новости"),
        "video_weekly": ("Видео-разбор недели", "Как связаны новости этой недели"),
        "finish_daily": "Этот выпуск прочитан",
        "finish_weekly": "Неделя, сведённая в закономерности",
        "cta_daily": ("Хотите получить это завтра на почту?", "Ежедневная сводка и недельный обзор.", "Подписаться на рассылку →"),
        "cta_daily_top": (
            "Получайте эту сводку на почту каждый день",
            "Сводка, а затем модели, цены и релизы за день. Около пяти минут.",
            "Получить следующую",
        ),
        "cta_weekly": ("Получите обзор следующей недели на почту.", "И ежедневную сводку каждый день.", "Подписаться на рассылку →"),
        "weekly_kicker": "Недельный отчёт о закономерностях",
        "weekly_title": "Сдвигов в ИИ за неделю: {n}",
        "weekly_range": "{week} · просмотрено статей: {total}",
        "focus_items": "материалов: {n}",
    },
    "zh-tw": {
        "h1_daily": "每日回顧",
        "h1_weekly": "每週回顧",
        "archive_day": "日期",
        "archive_week": "週",
        "counts": "{total} 篇文章 · {cats} 個類別",
        "tldr_daily": "30 秒摘要",
        "tldr_weekly": "本週訊號",
        "items": "{n} 則",
        "item": "{n} 則",
        "details": "詳細",
        "brief": "閱讀摘要",
        "do_this": "可以這樣做：",
        "topic": "主題：{title}",
        "detailed": "完整",
        "scan": "瀏覽",
        "expand": "展開",
        "collapse": "收合",
        "video_label": "想用看的？",
        "video_meta": "{meta}。按下播放後才從 YouTube 載入。",
        "video_in": "{blurb} · {duration}",
        "video_lang": "英文",
        "video_daily": ("每日解說影片", "今天的新聞如何串起來"),
        "video_weekly": ("每週解說影片", "本週的新聞如何互相關聯"),
        "finish_daily": "這一期讀完了",
        "finish_weekly": "把這一週整理成趨勢",
        "cta_daily": ("明天直接寄到信箱？", "每日簡報與每週回顧。", "訂閱電子報 →"),
        "cta_daily_top": (
            "每天把這份 30 秒摘要寄到你的信箱",
            "先看摘要，再看當天的模型、價格與更新，大約五分鐘。",
            "從下一期開始收",
        ),
        "cta_weekly": ("用 email 接收下週回顧。", "每天也有每日簡報。", "訂閱電子報 →"),
        "weekly_kicker": "每週趨勢報告",
        "weekly_title": "本週影響 AI 的 {n} 個轉變",
        "weekly_range": "{week} · 檢閱 {total} 篇文章",
        "focus_items": "{n} 則",
    },
}


def recap_copy(locale: str = "en") -> dict:
    return RECAP_COPY.get(locale, RECAP_COPY["en"])


def og_dek(recap: dict) -> str:
    """Share-card summary line: the recap's first highlight, the same bullet
    the page leads with ("In 30 seconds" / "The week in signals")."""
    for item in recap.get("highlights") or []:
        text = squeeze(item if isinstance(item, str) else (item or {}).get("text"))
        if text:
            return clip(text, 200)
    return ""


def og_week_dateline(week: str, start: str, end: str) -> str:
    """e.g. 'Oct 3 – 9, 2026'; falls back to the ISO week id."""
    try:
        a, b = date.fromisoformat(start), date.fromisoformat(end)
    except Exception:
        return week
    if a.year != b.year:
        return f"{a.strftime('%b')} {a.day}, {a.year} – {b.strftime('%b')} {b.day}, {b.year}"
    if a.month != b.month:
        return f"{a.strftime('%b')} {a.day} – {b.strftime('%b')} {b.day}, {b.year}"
    return f"{a.strftime('%b')} {a.day} – {b.day}, {b.year}"


def og_storyline_dateline(sl: dict) -> str:
    """e.g. 'Updated Oct 8, 2026' from the storyline's last update."""
    raw = str(sl.get("last_updated") or "")[:10]
    try:
        d = date.fromisoformat(raw)
    except Exception:
        return ""
    return f"Updated {d.strftime('%b')} {d.day}, {d.year}"


def safe_http_url(value) -> str:
    s = str(value or "").strip()
    return s if s.startswith("http://") or s.startswith("https://") else "#"


def render_intro(recap: dict, label: str = "In 30 seconds") -> str:
    paras = intro_paragraphs(recap.get("intro"))
    highlights = [squeeze(h) for h in recap.get("highlights") or [] if squeeze(h)]
    if not paras and not highlights:
        return ""
    tldr = ""
    if highlights:
        items = "".join(f"<li>{escape(h)}</li>" for h in highlights)
        tldr = (
            f'<div class="tldr"><p class="tldr-label">{escape(label)}</p>'
            f"<ul>{items}</ul></div>"
        )
    body = "".join(f"<p>{escape(p)}</p>" for p in paras)
    return f'<div class="intro">{tldr}{body}</div>'



EVIDENCE_LABELS = {
    "source-measured": "Source measured",
    "source-claimed": "Source claim",
    "editorial-inference": "Editorial inference",
}


def render_playbook_takeaway(card: dict, track: str) -> str:
    """Render one validated source-backed Playbook card inside a recap item."""
    evidence = card.get("evidence") if isinstance(card.get("evidence"), dict) else {}
    evidence_kind = str(evidence.get("kind") or "")
    evidence_label = EVIDENCE_LABELS.get(evidence_kind, "")
    topic_url = str(card.get("topic_url") or "")
    edition_date = str(card.get("edition_date") or "")
    primary_url = f"{topic_url}#{card.get('id')}" if topic_url.startswith("/topic/") else (
        f"/playbook?date={quote(edition_date)}" if edition_date else "/playbook"
    )
    return (
        '<aside class="playbook-takeaway" aria-label="Playbook takeaway">'
        '<p class="playbook-label"><span class="ico ico-lightbulb" aria-hidden="true"></span> Playbook takeaway</p>'
        f'<p class="playbook-problem"><span>Problem</span>{escape(squeeze(card.get("problem")))}</p>'
        f'<p class="playbook-apply"><span>Apply</span>{escape(squeeze(card.get("apply")))}</p>'
        f'<p class="playbook-result"><span>Expected</span>{escape(squeeze(card.get("result")))}</p>'
        '<p class="playbook-links">'
        f'<span>{escape(evidence_label)}</span>'
        f'<a href="{escape(primary_url)}" data-track="{escape(track)}">Open guide →</a>'
        '</p></aside>'
    )


_BRIEFS: dict[str, dict[str, str]] = {}


def story_briefs(locale: str) -> dict[str, str]:
    """Archived briefs for a language, ``{sid: brief}``."""
    if locale not in _BRIEFS:
        _BRIEFS[locale] = brief_archive.load(ROOT, locale)
    return _BRIEFS[locale]


@functools.cache
def topic_pages(locale: str) -> dict[str, topic_links.Link]:
    return topic_links.topic_pages(ROOT / "data", WEB_DIR, locale)


def topic_link_html(topic: topic_links.Link, label: str) -> str:
    lang = f' lang="{topic.lang}"' if topic.lang else ""
    link = f'<a href="{escape(topic.href)}" data-track="recap-topic"{lang}>{escape(topic.title)}</a>'
    return f'<p class="art-topic">{label.format(title=link)}</p>'


def render_categories(
    recap: dict,
    track: str,
    story_sids: set[str] | None = None,
    *,
    playbook_index: dict[str, dict] | None = None,
    playbook_cap: int = 0,
    locale: str = "en",
) -> str:
    copy = recap_copy(locale)
    cats = [c for c in recap.get("categories") or [] if isinstance(c, dict)]
    toc = ""
    if len(cats) > 1:
        links = "".join(
            f'<a href="#{escape(str(c.get("slug") or c.get("name") or ""))}">'
            f'{escape(str(c.get("name") or ""))} ({len(c.get("articles") or [])})</a>'
            for c in cats
        )
        if track == "weekly-link":
            toc = (
                f'<nav class="toc">'
                f'<div class="toc-links">{links}</div>'
                f'<div class="view-mode-selector">'
                f'<button id="toggle-detailed" class="view-btn active" type="button">{escape(copy["detailed"])}</button>'
                f'<button id="toggle-scan" class="view-btn" type="button">{escape(copy["scan"])}</button>'
                f'</div>'
                f'</nav>'
            )
        else:
            toc = f'<nav class="toc">{links}</nav>'

    sections = []
    playbook_rendered = 0
    playbook_seen: set[str] = set()
    for c in cats:
        arts = []
        for a, topic in zip(c.get("articles") or [], recap_fields.topic_links(c, topic_pages(locale))):
            if not isinstance(a, dict):
                continue
            href = safe_http_url(a.get("url"))
            pub = iso_or_none(a.get("published"))
            pub_badge = ""
            if pub:
                d = datetime.fromisoformat(pub)
                pub_badge = f'<span class="badge badge-date">{escape(fmt_short_date(d, locale))}</span>'
            src_label = gnews_source_badge_label(a) if a.get("source") else ""
            src_badge = f'<span class="badge badge-source">{escape(src_label)}</span>' if src_label else ""
            # Internal link to the story permalink page (hub -> spoke), kept
            # alongside the external title link so titles still go to sources.
            sid = story_sid(a.get("url")) if href != "#" else ""
            detail_link = (
                f'<a class="badge badge-link" href="/story/{sid}" data-track="story-link">{escape(copy["details"])}</a>'
                if story_sids and sid in story_sids
                else ""
            )
            toggle_btn = ""
            if track == "weekly-link":
                toggle_btn = (
                    f'<button class="art-toggle-btn" type="button" aria-expanded="false" '
                    f'data-expand="{escape(copy["expand"])}" data-collapse="{escape(copy["collapse"])}">'
                    f'{escape(copy["expand"])}</button>'
                )
            summary = (
                f'<p class="art-summary">{escape(squeeze(a.get("summary")))}</p>'
                if squeeze(a.get("summary"))
                else ""
            )
            brief_text = story_briefs(locale).get(story_sid(a.get("url"))) if href != "#" else None
            brief = (
                f'<details class="art-brief"><summary>{escape(copy["brief"])}</summary>'
                f"<p>{escape(brief_text)}</p></details>"
                if brief_text
                else ""
            )
            action = (
                f'<p class="art-do"><strong>{escape(copy["do_this"])}</strong> {escape(squeeze(a["do_this"]))}</p>'
                if a.get("do_this")
                else ""
            )
            topic_line = topic_link_html(topic, copy["topic"]) if topic else ""
            takeaway = ""
            if (
                sid
                and not action  # one action per story
                and playbook_index
                and playbook_rendered < playbook_cap
                and sid not in playbook_seen
                and isinstance(playbook_index.get(sid), dict)
            ):
                takeaway = render_playbook_takeaway(
                    playbook_index[sid], track.replace("-link", "-playbook")
                )
                playbook_rendered += 1
                playbook_seen.add(sid)
            arts.append(
                '<article>'
                f'<h3><a href="{escape(href)}" target="_blank" rel="noopener" data-track="{track}">'
                f'{escape(squeeze(a.get("title")) or "Untitled")}</a></h3>'
                f'<div class="art-meta">{src_badge}{pub_badge}{detail_link}{toggle_btn}</div>'
                f"{summary}{action}{brief}{topic_line}{takeaway}</article>"
            )
        n = len(arts)
        cat_summary = (
            f'<p class="cat-summary">{escape(squeeze(c.get("summary")))}</p>'
            if squeeze(c.get("summary"))
            else ""
        )
        sections.append(
            f'<section class="cat" id="{escape(str(c.get("slug") or c.get("name") or ""))}">'
            f'<h2>{escape(str(c.get("name") or ""))} <span class="count">{escape((copy["item"] if n == 1 else copy["items"]).format(n=n))}</span></h2>'
            f'{cat_summary}<div class="articles">{"".join(arts)}</div></section>'
        )

    if playbook_index:
        capped = max(0, len({
            story_sid(a.get("url"))
            for c in cats
            for a in c.get("articles") or []
            if isinstance(a, dict) and playbook_index.get(story_sid(a.get("url")))
        }) - playbook_rendered)
        print(
            f"recap_playbook_matched={playbook_rendered} "
            f"recap_playbook_capped={capped} track={track}"
        )
    return toc + "".join(sections)


def render_archive_select(options: list[tuple[str, str]], current: str, label: str) -> str:
    """Static Previous/Current/Next picker; options are newest first."""
    opts = "".join(
        f'<option value="{escape(href)}"{" selected" if href == current else ""}>{escape(text)}</option>'
        for href, text in options
    )
    current_index = next(
        (index for index, (href, _text) in enumerate(options) if href == current),
        -1,
    )
    previous_item = (
        options[current_index + 1]
        if current_index >= 0 and current_index + 1 < len(options)
        else None
    )
    next_item = (
        options[current_index - 1] if current_index > 0 else None
    )

    def direction(item: tuple[str, str] | None, name: str, glyph: str) -> str:
        if not item:
            return (
                f'<span class="site-context-disabled" aria-hidden="true">{glyph}</span>'
            )
        href, text = item
        return (
            f'<a href="{escape(href)}" aria-label="{escape(name)}: {escape(text)}">'
            f'{glyph}</a>'
        )

    return (
        f'<div class="site-context" aria-label="Choose {escape(label.lower())}">'
        f'{direction(previous_item, f"Previous {label.lower()}", ICON_PREV)}'
        f'<label class="archive muted"><span>{escape(label)}</span>'
        f'<select id="archive" aria-label="Choose {escape(label.lower())}">{opts}</select></label>'
        f'{direction(next_item, f"Next {label.lower()}", ICON_NEXT)}'
        f'</div>'
    )


def publisher_node(base_url: str) -> dict:
    """schema.org Organization for the publisher, with a logo (rich-result req)."""
    return {
        "@type": "Organization",
        "name": SITE_NAME,
        "url": base_url + "/",
        "logo": {"@type": "ImageObject", "url": base_url + LOGO_PATH},
    }


def breadcrumb_node(base_url: str, trail: list[tuple[str, str]]) -> dict:
    """BreadcrumbList from (name, path) pairs, e.g. [('Home','/'),('Daily','/daily')]."""
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": i + 1,
                "name": name,
                "item": base_url + path,
            }
            for i, (name, path) in enumerate(trail)
        ],
    }


def article_node(
    *,
    type_: str,
    title: str,
    description: str,
    canonical: str,
    published: str | None,
    base_url: str,
    image: str = "",
    source_url: str = "",
    modified: str | None = None,
) -> dict:
    """schema.org Article/NewsArticle node for a recap, story, or storyline."""
    node: dict = {
        "@type": type_,
        "headline": title,
        "description": description,
        "mainEntityOfPage": canonical,
        "publisher": publisher_node(base_url),
    }
    if published:
        node["datePublished"] = published
    if modified:
        node["dateModified"] = modified
    if image.startswith(("http://", "https://")):
        node["image"] = image
    if source_url.startswith(("http://", "https://")):
        node["isBasedOn"] = source_url  # the original we summarize/link to
    return node


def json_ld_script(nodes: list[dict]) -> str:
    """One <script> carrying a @graph of schema.org nodes (or a single node)."""
    nodes = [n for n in nodes if n]
    if not nodes:
        return ""
    if len(nodes) == 1:
        payload = {"@context": "https://schema.org", **nodes[0]}
    else:
        payload = {"@context": "https://schema.org", "@graph": nodes}
    # Page text must never be able to close the surrounding </script>.
    encoded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f'\n  <script type="application/ld+json">{encoded}</script>'


def render_head(
    *,
    title: str,
    description: str,
    canonical: str,
    published: str | None,
    image: str = "",
    og_type: str = "article",
    robots: str = "",
    json_ld: list[dict] | None = None,
    extra_css: str = "",
    alternate_links: list[tuple[str, str]] | None = None,
    lang: str = "en",
) -> str:
    og_published = (
        f'\n  <meta property="article:published_time" content="{escape(published)}" />'
        if published and og_type == "article"
        else ""
    )
    # Fall back to the branded default card so every static page shares with an
    # image. Origin is derived from the canonical URL (which already carries the
    # configured base URL) so a custom --base-url stays consistent.
    if not image.startswith(("http://", "https://")):
        split = urlsplit(canonical)
        if split.scheme and split.netloc:
            image = f"{split.scheme}://{split.netloc}{DEFAULT_OG_IMAGE}"
    has_image = image.startswith(("http://", "https://"))
    og_image = (
        f'\n  <meta property="og:image" content="{escape(image)}" />'
        f'\n  <meta name="twitter:image" content="{escape(image)}" />'
        if has_image
        else ""
    )
    robots_meta = (
        f'\n  <meta name="robots" content="{escape(robots)}" />' if robots else ""
    )
    twitter_card = "summary_large_image" if has_image else "summary"
    ld = json_ld_script(json_ld or [])
    alternates = ""
    if alternate_links:
        alternates = "\n".join(
            f'  <link rel="alternate" hreflang="{escape(lang)}" href="{escape(href)}" />'
            for lang, href in alternate_links
        )
        alternates = "\n" + alternates
    return f"""\
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />{robots_meta}
  <title>{escape(title)} | {escape(SITE_NAME)}</title>
  <meta name="description" content="{escape(description)}" />
  <link rel="canonical" href="{escape(canonical)}" />{alternates}
  <link rel="icon" href="/favicon.svg" type="image/svg+xml" />
  <link rel="icon" href="/favicon-32.png" sizes="32x32" type="image/png" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
  <link rel="manifest" href="{render_home.manifest_href(lang)}" />
  <meta name="apple-mobile-web-app-title" content="LLM Digest" />
  <meta property="og:type" content="{escape(og_type)}" />
  <meta property="og:site_name" content="{escape(SITE_NAME)}" />
  <meta property="og:title" content="{escape(title)}" />
  <meta property="og:description" content="{escape(description)}" />
  <meta property="og:url" content="{escape(canonical)}" />{og_published}{og_image}
  <meta name="twitter:card" content="{twitter_card}" />
  <meta name="twitter:title" content="{escape(title)}" />
  <meta name="twitter:description" content="{escape(description)}" />{ld}
  <link rel="alternate" type="application/rss+xml" title="{escape(SITE_NAME)} feed" href="/rss.xml" />
  <meta name="theme-color" content="#fbfaf8" media="(prefers-color-scheme: light)" />
  <meta name="theme-color" content="#171615" media="(prefers-color-scheme: dark)" />
  <link rel="stylesheet" href="/ui.css?v=20261225-comfort" />
  <link rel="preload" href="/fonts/Geist-Variable.woff2" as="font" type="font/woff2" crossorigin />
  <link rel="preload" href="/fonts/GeistMono-Variable.woff2" as="font" type="font/woff2" crossorigin />
  <link rel="stylesheet" href="/site-chrome.css?v={SITE_CHROME_ASSET_VERSION}" />
  {POSTHOG_CLIENT_TAG}
  {chrome_fragments(lang)["scripts"]}
  <script defer src="/subscribe-inline.js?v={SITE_CHROME_ASSET_VERSION}"></script>
  <script>
{THEME_BOOT_JS}  </script>
  <style>
{PAGE_CSS}{extra_css}  </style>"""


def chrome_fragments(lang: str, section: str = "") -> dict[str, str]:
    """The page chrome of a generated page in ``lang``: ``site_chrome``'s bar,
    menu, recap switch and footer, the page actions, and the scripts that
    localize the shared chrome.

    ``localize_static_html_page`` swaps each English fragment of a rendered
    English page for the same fragment in the page's language, so both paths
    share one source of chrome text (``config/ui/<code>.json``).
    """
    ui = locales.ui(lang)
    attr = lambda value: escape(value, quote=True)  # noqa: E731
    text = lambda value: escape(value, quote=False)  # noqa: E731
    links = render_home.localized_links(lang)
    link = lambda path: links.get(path, path)  # noqa: E731
    dictionary = (
        "" if lang == locales.DEFAULT else f'<script defer src="{render_home.ui_text_src(lang)}"></script>\n  '
    )
    return {
        "scripts": f'{dictionary}<script defer src="/site-chrome.js?v={SITE_CHROME_ASSET_VERSION}"></script>',
        "bar": site_chrome.bar(lang, link, section),
        "menu": site_chrome.menu(lang, link, section),
        "recap_switch": site_chrome.recap_switch(lang, link, section),
        "actions_open": f'<div class="site-actions-fallback" aria-label="{attr(ui["chrome.pageActions"])}">',
        "theme": (
            f'<button id="themeToggle" type="button" aria-label="{attr(ui["chrome.themeToggle"])}" title="{attr(ui["chrome.themeToggle"])}">'
            '<span class="ico ico-moon" aria-hidden="true"></span><span class="ico ico-sun" aria-hidden="true"></span></button>'
        ),
        "json_label": f'>{text(ui["chrome.viewJson"])}</a>',
        "share_label": f' data-copied-label="{attr(ui["share.copied"])}">{text(ui["chrome.sharePage"])}</button>',
        "footer": site_chrome.footer(lang, link),
    }


def render_page(
    *,
    title: str,
    description: str,
    canonical: str,
    published: str | None,
    h1: str,
    meta_line: str,
    json_href: str,
    archive: str,
    recap_title: str,
    recap_range: str,
    intro_html: str,
    body_html: str,
    image: str = "",
    title_html: str = "",
    og_type: str = "article",
    robots: str = "",
    json_ld: list[dict] | None = None,
    extra_js: str = "",
    extra_css: str = "",
    lang: str = "en",
    alternate_links: list[tuple[str, str]] | None = None,
    language_links: list[tuple[str, str, str]] | None = None,
) -> str:
    section = site_section_for_url(canonical)
    chrome = chrome_fragments(lang, section)
    json_link = (
        f'\n        <a href="{escape(json_href)}"{chrome["json_label"]}' if json_href else ""
    )
    share_btn = (
        f'\n        <button type="button" class="menu-share" data-share-url="{escape(canonical)}"'
        f' data-share-title="{escape(title)}"{chrome["share_label"]}'
    )
    language_actions = "".join("\n        " + render_home.language_link(*link) for link in language_links or [])
    heading = title_html or f'<h2 class="recap-title">{escape(recap_title)}</h2>'
    range_line = (
        f'<p class="recap-range">{escape(recap_range)}</p>'
        if recap_range
        else "<!-- range is included in the custom hero -->"
    )
    # A page with no ``h1`` carries its own in ``title_html``.
    page_heading = (
        f"""
      <div class="site-page-heading">
        <h1>{h1}</h1>
        <p id="meta" class="muted">{escape(meta_line)}</p>
      </div>"""
        if h1
        else ""
    )
    page = f"""<!doctype html>
<html lang="{escape(lang)}">
<head>
{render_head(title=title, description=description, canonical=canonical, published=published, image=image, og_type=og_type, robots=robots, json_ld=json_ld, extra_css=extra_css, alternate_links=alternate_links, lang=lang)}
</head>
<body>
  <main>
    <header class="site-chrome" data-site-section="{escape(section)}">
      {chrome["bar"]}{page_heading}
      {chrome["recap_switch"]}
      {chrome["menu"]}
      {chrome["actions_open"]}{json_link}{share_btn}{language_actions}
        {chrome["theme"]}
      </div>

{archive}
    </header>

    <section id="recap">
      {heading}
      {range_line}
      {intro_html}
      {body_html}
    </section>

    {chrome["footer"]}
  </main>
  <script>
{PAGE_JS}{extra_js}  </script>

  {NAV_UPDATES_TAG}


  <!-- Bubble Buddy mascot: decorative WebGL character, lazy-loaded on idle,
       skipped under prefers-reduced-motion. Never affects initial load. -->
  <script type="module">
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) {{
      const go = () => import('/mascot/mascot.js').catch(() => {{}});
      'requestIdleCallback' in window ? requestIdleCallback(go, {{ timeout: 5000 }}) : setTimeout(go, 2500);
    }}
  </script>
</body>
</html>
"""
    if lang != locales.DEFAULT:
        # Localized pages link to the signup page in their language, which
        # preselects that language's email edition.
        page = page.replace('href="/subscribe"', f'href="{locales.path(lang, "/subscribe")}"')
    return page


def subscribe_cta_html(
    placement: str,
    title: str,
    detail: str,
    label: str = "Get the email digest →",
) -> str:
    return (
        '<aside class="subscribe-cta" aria-label="Email subscription">'
        f'<p><strong>{escape(title)}</strong><br><span class="muted">{escape(detail)}</span></p>'
        f'<a href="/subscribe" role="button" data-subscribe-channel="email" '
        f'data-subscribe-placement="{escape(placement)}" data-subscribe-inline>{escape(label)}</a></aside>'
    )


# Runs as the page parses, so a reader who already gets the email never sees the
# panel, and the page does not move when it goes. An email link also hides it:
# only a subscriber's mail carries one, and a mail app's own browser does not
# know its reader is subscribed. The form at the end of the page stays.
DAILY_TOP_CTA_JS = (
    "<script>(function(e){try{"
    'if(localStorage.getItem("ai_feed_email_subscribed_v1")==="1"'
    '||new URLSearchParams(location.search).get("utm_source")==="email")e.hidden=true;'
    "}catch(_){}})(document.currentScript.previousElementSibling)</script>"
)


def daily_top_cta_html(recap: dict, locale: str = "en") -> str:
    """The signup panel under the daily recap's 30-second summary.

    Empty when the edition has no summary, because the panel's title names it.
    """
    if not any(squeeze(h) for h in recap.get("highlights") or []):
        return ""
    title, detail, button = recap_copy(locale)["cta_daily_top"]
    return (
        '<aside class="subscribe-cta subscribe-cta-top" aria-label="Email subscription">'
        f'<p><strong>{escape(title)}</strong><br><span class="muted">{escape(detail)}</span></p>'
        '<a href="/subscribe" role="button" data-subscribe-channel="email" '
        'data-subscribe-placement="daily_top" data-subscribe-inline '
        f'data-subscribe-button="{escape(button)}">{escape(button)} →</a></aside>'
        f"{DAILY_TOP_CTA_JS}"
    )


def site_section_for_url(url: str) -> str:
    """Map a canonical/detail URL to its parent site destination."""
    path = urlsplit(url).path.rstrip("/") or "/"
    for code in locales.others(locales.DEFAULT):
        prefix = locales.get(code).path_prefix
        if path.startswith(prefix + "/"):
            path = path[len(prefix):] or "/"
    if path == "/" or path.startswith("/story/"):
        return "/"
    if path == "/daily" or path.startswith("/daily/"):
        return "/daily"
    if path == "/weekly" or path.startswith("/weekly/"):
        return "/weekly"
    if path == "/community" or path.startswith("/community/"):
        return "/community"
    if path == "/storylines" or path.startswith("/storyline/"):
        return "/storylines"
    if path == "/playbook" or path.startswith("/playbook/"):
        return "/playbook"
    if path == "/map" or path.startswith("/topic/"):
        return "/map"
    if path == "/foundations" or path.startswith("/foundations/"):
        return "/foundations"
    if path == "/models" or path.startswith("/models/"):
        return "/models"
    if path == "/skills" or path.startswith("/skills/"):
        return "/skills"
    if path == "/voices":
        return "/voices"
    if path == "/subscribe":
        return "/subscribe"
    return ""


def alternate_links_for_path(
    base_url: str,
    source_path: str,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[tuple[str, str]] | None:
    pages = (i18n_pages or {}).get(source_path) or []
    if not pages:
        return None
    english_url = f"{base_url}{source_path}"
    links = [("en", english_url)]
    links += [(str(page["locale"]), f"{base_url}{page['canonical_path']}") for page in pages]
    links.append(("x-default", english_url))
    return links


def language_links_for_path(
    source_path: str,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[tuple[str, str, str]]:
    links: list[tuple[str, str, str]] = []
    for page in (i18n_pages or {}).get(source_path) or []:
        locale = str(page["locale"])
        label = str(page.get("language_label") or locale)
        links.append((locale, str(page["canonical_path"]), label))
    return links


def load_recaps(directory: Path, file_re: re.Pattern, id_field: str) -> list[dict]:
    recaps = []
    if not directory.is_dir():
        return recaps
    for path in sorted(directory.glob("*.json")):
        if not file_re.match(path.name):
            continue
        data = load_json(path)
        if isinstance(data, dict) and data.get(id_field) and data.get("categories"):
            recaps.append(data)
    recaps.sort(key=lambda r: str(r.get(id_field)), reverse=True)
    return recaps


def meta_line_for(recap: dict, locale: str = "en") -> str:
    cats = recap.get("categories") or []
    total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
    return recap_copy(locale)["counts"].format(total=total, cats=len(cats))


# The explainer-video block is shared by the daily and weekly recaps.
RECAP_VIDEO_CSS = """\
    .recap-video { display:grid; grid-template-columns:minmax(14rem,.7fr) minmax(0,1.3fr); gap:1.4rem 2.2rem;
      align-items:center; margin:0 0 1.6rem; padding:0 0 1.5rem; border-bottom:1px solid var(--border); }
    .recap-video { scroll-margin-top:1rem; }
    .video-label { margin:0 0 .4rem; text-transform: none; letter-spacing: 0; font-size: .8125rem;
      font-weight:700; color:var(--label); font-family:var(--font-mono); }
    .video-title { margin:0 0 .45rem; font-size:1.2rem; line-height:calc(1.25 + var(--lead, 0)); }
    .video-meta { margin:0; color:var(--muted); font-size:.9375rem; line-height:calc(1.5 + var(--lead, 0)); }
    .video-frame { position:relative; aspect-ratio:16/9; width:100%; border:1px solid var(--border);
      border-radius:6px; overflow:hidden; background:#000; }
    .video-frame iframe, .video-play, .video-play img { position:absolute; inset:0; width:100%; height:100%; border:0; display:block; }
    .video-play img { object-fit:cover; }
    .video-play::after { content:""; position:absolute; inset:0; background:linear-gradient(180deg,transparent 55%,rgba(0,0,0,.35)); }
    .video-btn { position:absolute; z-index:1; left:50%; top:50%; width:4.2rem; height:4.2rem; margin:-2.1rem 0 0 -2.1rem;
      border-radius:50%; background:var(--accent); color:var(--on-accent); display:grid; place-items:center; font-size:1.5rem;
      padding-left:.2rem; box-sizing:border-box; transition:transform .15s ease; }
    .video-play:hover .video-btn, .video-play:focus-visible .video-btn { transform:scale(1.08); }
    @media (max-width:760px) { .recap-video { grid-template-columns:1fr; gap:1rem; } }
"""

# Readability rules shared by the daily and weekly recap pages, appended last
# so they win over the per-page rules above them.
RECAP_READABLE_CSS = """\
    .art-do { margin:.45rem 0 0; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .art-do strong { margin-right:.3rem; color:var(--accent); }
    .art-topic { margin:.45rem 0 0; color:var(--muted); font-size:.8125rem; line-height:calc(1.5 + var(--lead, 0)); }
    .toc a { font-family:var(--font-sans); font-size:.8125rem; line-height:calc(1.35 + var(--lead, 0)); }
    .badge { font-size:.75rem; }
    .badge-source, .badge-link { font-family:var(--font-sans); font-size:.75rem; }
"""

DAILY_RECAP_CSS = RECAP_VIDEO_CSS + """\
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    .daily-hero { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(15rem,.65fr);
      gap:1.5rem 2.5rem; align-items:end; margin:2.3rem 0 1.6rem; }
    .daily-hero .recap-title { margin:0; max-width:48rem; font-family:var(--font-display);
      font-size:var(--title-size); font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); }
    .daily-date { margin:0 0 .3rem; color:var(--muted); text-align:right;
      font-family:var(--font-mono); font-size:.75rem; line-height:calc(1.6 + var(--lead, 0)); }
    .intro { display:grid; grid-template-columns:minmax(16rem,.8fr) minmax(0,1.2fr);
      gap:.7rem 2.2rem; padding:1.35rem 0 1.45rem; margin:0 0 1.4rem;
      border:0; border-top:1px solid var(--border); border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); background:transparent; font-size:1rem; }
    .intro .tldr { grid-column:1; grid-row:1 / span 8; margin:0; padding:0 1rem 0 0; border:0; }
    .intro > p { grid-column:2; margin:0; line-height:calc(1.62 + var(--lead, 0)); }
    .tldr-label { font-family:var(--font-mono); font-size: .8125rem;
      font-weight:700; letter-spacing: 0; text-transform: none; color:var(--label); }
    .tldr ul { margin:0; padding:0; list-style:none; gap:.6rem; }
    .tldr li { position:relative; padding-left:1rem; font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); }
    .tldr li::before { content:""; position:absolute; left:0; top:.47rem; width:6px; height:6px;
      border-radius:1px; background:var(--signal); }
    .toc { gap:0; border-top:1px solid var(--border); border-bottom:1px solid var(--border); }
    .toc a { flex:1; min-width:10rem; padding:.75rem .7rem; border:0;
      border-right:1px solid var(--border); border-radius:0;
      font-family:var(--font-mono); font-size:.75rem; color:var(--muted); }
    .toc a:last-child { border-right:0; }
    .toc a:hover { color:var(--accent); background:var(--brief-wash); }
    .cat { margin-bottom:2.5rem; }
    .cat h2 { padding-bottom:.7rem; margin:0; border-bottom:1px solid var(--border);
      font-family:var(--font-display); font-size:1.55rem; line-height:calc(1.2 + var(--lead, 0)); }
    .cat-summary { margin:.7rem 0 .2rem; color:var(--muted); font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .articles { gap:0; }
    article { display:grid; grid-template-columns:minmax(12rem,.62fr) minmax(0,1.38fr);
      gap:.35rem 2rem; padding:1rem 0; border:0; border-bottom:1px solid var(--border);
      border-radius:0; background:transparent; box-shadow:none; }
    article h3 { grid-column:1; grid-row:1 / span 3; margin:0;
      font-family:var(--font-display); font-size:1.12rem; line-height:calc(1.25 + var(--lead, 0)); }
    article h3 a:hover { color:var(--accent); }
    .art-meta, .art-summary, .art-brief, .art-do, .art-topic { grid-column:2; }
    .art-meta { margin:0; }
    .badge { padding:0; border:0; border-radius: var(--radius-control); background:transparent; color:var(--muted);
      font-family:var(--font-mono); font-size:.75rem; }
    .art-summary { margin:0; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .art-brief { margin:.45rem 0 0; border:0; border-radius:0; overflow:visible; } .art-brief > summary { display:inline-flex; justify-content:flex-start; gap:.25rem; padding:.1rem 0; border:0; font-size:.8125rem; font-weight:600; color:var(--accent); } @media (pointer: coarse) { .art-brief > summary { border-block:10px solid transparent; margin-block:-10px; background-clip:padding-box; } } .art-brief > summary:hover { background:none; text-decoration:underline; text-underline-offset:3px; } .art-brief[open] > summary { border-bottom:0; } .art-brief > summary::after { width:.85em; height:.85em; } .art-brief > p { margin:.45rem 0 0; padding:.6rem .85rem; border-left:2px solid var(--accent); border-radius:0 8px 8px 0; background:color-mix(in srgb, var(--fg) 4%, transparent); font-size:.9375rem; line-height:1.7; color:var(--fg); }
    .playbook-takeaway { grid-column:2; margin:.75rem 0 0; padding:.8rem .9rem;
      border:0; border: 1px solid var(--border); background:var(--brief-wash); border-radius: 12px; }
    .playbook-takeaway p { margin:0 0 .45rem; font-size:.9375rem; line-height:calc(1.55 + var(--lead, 0)); }
    .playbook-takeaway p:last-child { margin-bottom:0; }
    .playbook-label, .playbook-takeaway p span:not(.ico) { font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--muted); }
    .playbook-takeaway p span:not(.ico) { display:block; margin-bottom:.12rem; }
    .playbook-apply { padding:.5rem .6rem; background:var(--card); font-size:.9375rem !important; }
    .playbook-links { display:flex; justify-content:space-between; gap:.75rem; align-items:center; }
    .playbook-links span { display:inline !important; margin:0 !important; }
    .finish-line { display:flex; align-items:center; gap:.8rem; margin:2.8rem 0 .6rem;
      font-family:var(--font-mono); font-size: .8125rem; color:var(--signal);
      letter-spacing: 0; text-transform: none; }
    .finish-line::before, .finish-line::after { content:""; height:1px; flex:1; background:var(--border); }
    .subscribe-cta { border:0; border: 1px solid var(--border); border-radius: 12px;
      background:var(--brief-wash); color:var(--brief-ink); }
    /* The panel under the summary: text beside the form on a wide page. The
       minimum height is the form's, so the text below does not move when the
       form replaces the link. */
    .subscribe-cta-top { min-height:12.5rem; margin:0 0 1.6rem; }
    .subscribe-cta-top p strong { font-size:1.125rem; }
    @media (min-width:861px) {
      .subscribe-cta-top { display:grid; min-height:8.75rem; grid-template-columns:minmax(0,1fr) minmax(0,1.1fr); gap:.75rem 1.75rem; }
      .subscribe-cta-top > a { justify-self:end; }
      .subscribe-cta-top .subscribe-inline { margin:0; }
    }
    @media (max-width:480px) { .subscribe-cta-top { min-height:18.5rem; align-content:flex-start; } }
    @media (max-width:560px) {
      main { padding-left:1rem; padding-right:1rem; }
      .daily-hero { grid-template-columns:1fr; gap:.8rem; margin-top:1.7rem; }
      .daily-date { text-align:left; }
      .intro { grid-template-columns:1fr; gap:1.1rem; }
      .intro .tldr, .intro > p { grid-column:1; grid-row:auto; }
      .toc a { min-width:50%; border-bottom:1px solid var(--border); }
      article { grid-template-columns:1fr; gap:.55rem; }
      article h3, .art-meta, .art-summary, .art-brief, .art-do, .art-topic, .playbook-takeaway { grid-column:1; grid-row:auto; }
    }
    @media (max-width:560px), (pointer:coarse) {
      .badge-link { display:inline-flex; align-items:center; justify-content:center; min-width:44px; min-height:44px; margin-block:-8px; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
""" + RECAP_READABLE_CSS


YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")

VIDEO_PLAYER_JS = (
    "<script>document.addEventListener('click',function(e){"
    "var a=e.target.closest&&e.target.closest('.video-play[data-video-id]');if(!a)return;"
    "e.preventDefault();var f=document.createElement('iframe');"
    "f.src='https://www.youtube-nocookie.com/embed/'+a.dataset.videoId+'?autoplay=1&rel=0';"
    "f.allow='autoplay; encrypted-media; picture-in-picture; fullscreen';f.allowFullscreen=true;"
    "f.title=a.dataset.title||'Video';a.replaceWith(f);});</script>"
)


def format_duration(seconds) -> str:
    try:
        total = int(round(float(seconds)))
    except (TypeError, ValueError):
        return ""
    return f"{total // 60}:{total % 60:02d}" if total > 0 else ""


VIDEO_COPY = {
    "daily": ("Daily explainer video", "How today's stories work"),
    "weekly": ("Weekly explainer video", "How this week's stories connect"),
}


def render_video(recap: dict, kind: str = "daily", locale: str = "en") -> str:
    """Click-to-load YouTube explainer for a recap; empty when it has none.

    The recap's optional ``video`` is ``{youtube_id, title?, duration_s?}``. The
    iframe loads only on click (youtube-nocookie), so the page stays fast and
    sets no third-party cookies until a reader plays it.
    """
    video = recap.get("video")
    if not isinstance(video, dict):
        return ""
    vid = str(video.get("youtube_id") or "")
    if not YOUTUBE_ID_RE.match(vid):
        return ""
    copy = recap_copy(locale)
    default_title, blurb = copy["video_daily" if kind == "daily" else "video_weekly"]
    title = squeeze(video.get("title")) or default_title
    if locale != "en":
        # The explainer is narrated in English; say so on localized pages.
        title = f"{default_title} ({copy['video_lang']})"
    duration = format_duration(video.get("duration_s"))
    meta = copy["video_in"].format(blurb=blurb, duration=duration) if duration else blurb
    return (
        '<section class="recap-video" id="video" aria-label="Video explainer"><div>'
        f'<p class="video-label">{escape(copy["video_label"])}</p>'
        f'<h3 class="video-title">{escape(title)}</h3>'
        f'<p class="video-meta">{escape(copy["video_meta"].format(meta=meta))}</p></div>'
        '<div class="video-frame">'
        f'<a class="video-play" href="https://youtu.be/{vid}" data-video-id="{vid}" '
        f'data-title="{escape(title)}" data-track="{kind}-video" aria-label="Play: {escape(title)}">'
        f'<img src="https://i.ytimg.com/vi/{vid}/hqdefault.jpg" alt="" loading="lazy" decoding="async">'
        '<span class="video-btn" aria-hidden="true">&#9654;</span></a></div>'
        f'{VIDEO_PLAYER_JS}</section>'
    )


def daily_hero(recap: dict, locale: str = "en") -> str:
    copy = recap_copy(locale)
    day = str(recap.get("date") or "")
    cats = recap.get("categories") or []
    total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
    title = squeeze(recap.get("title")) or day
    return (
        '<section class="daily-hero"><div>'
        f'<h2 class="recap-title">{escape(title)}</h2></div><div>'
        f'<p class="daily-date">{escape(fmt_long_date(day, locale))}<br>'
        f'{escape(copy["counts"].format(total=total, cats=len(cats)))}</p></div></section>'
    )




def render_daily_pages(
    base_url: str,
    story_sids: set[str] | None = None,
    playbook_index: dict[str, dict] | None = None,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[str]:
    recaps = load_recaps(DAILY_DIR, DATE_FILE_RE, "date")
    out_dir = WEB_DIR / "daily"
    archive_options = [
        (f"/daily/{r['date']}", f"{r['date']} · {squeeze(r.get('title'))}") for r in recaps
    ]
    ids = []

    def build(recap: dict, canonical: str, trail: list[tuple[str, str]]) -> str:
        day = str(recap["date"])
        source_path = f"/daily/{day}"
        cats = recap.get("categories") or []
        total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
        title = squeeze(recap.get("title")) or f"Daily recap — {day}"
        description = recap_description(recap)
        published = iso_or_none(recap.get("generated_at"))
        og_rel = og_cards.ensure(
            "daily",
            day,
            kicker="The daily brief",
            title=title,
            stats=f"{total} articles · {len(cats)} categories",
            dateline=fmt_long_date(day),
            dek=og_dek(recap),
        )
        return render_page(
            title=title,
            description=description,
            canonical=canonical,
            published=published,
            h1="Daily recap",
            meta_line=meta_line_for(recap),
            json_href=f"/api/daily?date={day}",
            archive=render_archive_select(archive_options, f"/daily/{day}", "Day"),
            recap_title=squeeze(recap.get("title")) or day,
            recap_range="",
            title_html=daily_hero(recap),
            intro_html=render_intro(recap) + daily_top_cta_html(recap),
            body_html=render_video(recap)
            + render_categories(
                recap,
                "daily-link",
                story_sids,
                playbook_index=playbook_index,
                playbook_cap=3,
            )
            + '<p class="finish-line">You are caught up for this edition</p>'
            + subscribe_cta_html(
                "daily_end",
                "Want this in your inbox tomorrow?",
                "Get the daily brief and weekly recap.",
            ),
            image=f"{base_url}{og_rel}" if og_rel else "",
            json_ld=[
                article_node(
                    type_="NewsArticle",
                    title=title,
                    description=description,
                    canonical=canonical,
                    published=published,
                    base_url=base_url,
                ),
                breadcrumb_node(base_url, trail),
            ],
            extra_css=DAILY_RECAP_CSS,
            alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
            language_links=language_links_for_path(source_path, i18n_pages),
        )

    for recap in recaps:
        day = str(recap["date"])
        html = build(
            recap,
            f"{base_url}/daily/{day}",
            [("Home", "/"), ("Daily recap", "/daily"), (day, f"/daily/{day}")],
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{day}.html").write_text(html, encoding="utf-8")
        ids.append(day)
    # The bare /daily URL is the one people share and search lands on; serve it
    # the latest edition pre-rendered (canonical to itself — it's the hub whose
    # content rotates daily) instead of the client-rendered shell.
    if recaps:
        html = build(
            recaps[0],
            f"{base_url}/daily",
            [("Home", "/"), ("Daily recap", "/daily")],
        )
        (out_dir / "index.html").write_text(html, encoding="utf-8")
    prune_orphans(out_dir, DATE_HTML_RE, {f"{i}.html" for i in ids})
    return ids


def render_community_pages(base_url: str) -> list[tuple[str, str | None]]:
    """``/community`` index and one page per agent-written post, en and ko.

    Returns ``(path, lastmod)`` pairs for the sitemap. Posts are validated
    against their recaps by ``community.iter_posts``; an invalid post is skipped.
    Also writes ``data/community/index.json``, the posts these pages publish.
    """
    rows = community.iter_posts()
    community.write_index(rows)
    written: list[tuple[str, str | None]] = []
    keep: dict[Path, set[str]] = {}

    for locale in community.LOCALES:
        copy = community.COPY[locale]
        prefix = locales.get(locale).path_prefix
        root_dir = WEB_DIR / prefix.lstrip("/") / "community"
        local_rows = [r for r in rows if community.thread_for(r["post"], locale)]
        for row in local_rows:
            kind, edition, post, recap = row["kind"], row["edition"], row["post"], row["recap"]
            t = community.thread_for(post, locale)
            path = community.post_path(kind, edition, locale)
            canonical = f"{base_url}{path}"
            title = squeeze(t.get("title"))
            label = community.edition_label(kind, recap, locale)
            first = next(iter(community.lines(t.get("body"))), "")
            description = clip(f"{copy['kind'][kind]} · {label}. {first}", 250)
            published = iso_or_none(post.get("generated_at"))
            # Link only the languages this post has a thread in: a post written
            # before a language was added keeps its links between the others.
            present = [c for c in locales.LOCALES if community.thread_for(post, c)]
            alternates = None
            language_links = None
            if len(present) > 1:
                alternates = [
                    *((c, f"{base_url}{community.post_path(kind, edition, c)}") for c in present),
                    ("x-default", f"{base_url}{community.post_path(kind, edition, locales.DEFAULT)}"),
                ]
                language_links = [
                    (o, community.post_path(kind, edition, o), locales.get(o).label) for o in present if o != locale
                ]
            back = copy["back_to_index"]
            hero = (
                '<section class="community-hero">'
                f'<p class="community-kicker"><a href="{prefix}/community">{back}</a></p>'
                "</section>"
            )
            html = render_page(
                title=f"{title} · {copy['section']}",
                description=description,
                canonical=canonical,
                published=published,
                h1=copy["section"],
                meta_line=f"{copy['kind'][kind]} · {label}",
                json_href="",
                archive="",
                recap_title=title,
                recap_range="",
                title_html=hero,
                intro_html="",
                body_html=community.render_post_body(post, recap, kind, edition, locale),
                json_ld=[
                    article_node(
                        type_="DiscussionForumPosting",
                        title=title,
                        description=description,
                        canonical=canonical,
                        published=published,
                        base_url=base_url,
                    ),
                    breadcrumb_node(
                        base_url,
                        [("Home", "/"), (copy["section"], f"{prefix}/community"), (label, path)],
                    ),
                ],
                extra_css=community.THREAD_CSS,
                lang=locale,
                alternate_links=alternates,
                language_links=language_links,
            )
            # A localized thread is written with the post, never translated
            # after it, so it is always current for the English item.
            if locale != locales.DEFAULT:
                html = with_editorial_opened(html, community.post_path(kind, edition))
            out_dir = root_dir / kind
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{edition}.html").write_text(clean_generated_i18n_html(html), encoding="utf-8")
            keep.setdefault(out_dir, set()).add(f"{edition}.html")
            written.append((path, community.sort_date(kind, recap) or None))

        index_path = f"{prefix}/community"
        hero = (
            '<section class="community-hero">'
            f'<p class="community-dek">{escape(copy["index_dek"])}</p></section>'
        )
        html = render_page(
            title=f"{copy['index_title']} · LLM Digest",
            description=copy["index_dek"],
            canonical=f"{base_url}{index_path}",
            published=None,
            h1=copy["section"],
            meta_line=copy["n_threads"].format(n=len(local_rows)),
            json_href="",
            archive="",
            recap_title=copy["index_title"],
            recap_range="",
            title_html=hero,
            intro_html="",
            body_html=community.render_index_list(local_rows, locale),
            og_type="website",
            json_ld=[breadcrumb_node(base_url, [("Home", "/"), (copy["section"], index_path)])],
            extra_css=community.THREAD_CSS,
            lang=locale,
            alternate_links=[
                *((c, f"{base_url}{locales.path(c, '/community')}") for c in locales.LOCALES),
                ("x-default", f"{base_url}/community"),
            ],
            language_links=[(o, locales.path(o, "/community"), locales.get(o).label) for o in locales.others(locale)],
        )
        root_dir.mkdir(parents=True, exist_ok=True)
        (root_dir / "index.html").write_text(clean_generated_i18n_html(html), encoding="utf-8")
        written.append((index_path, None))

    for locale_dir in (WEB_DIR / locales.get(c).path_prefix.lstrip("/") / "community" for c in locales.LOCALES):
        for kind, spec in community.KINDS.items():
            html_re = DATE_HTML_RE if kind == "daily" else WEEK_HTML_RE
            out_dir = locale_dir / kind
            prune_orphans(out_dir, html_re, keep.get(out_dir, set()))
    return written


WEEKLY_RECAP_CSS = RECAP_VIDEO_CSS + """\
    :root, html[data-theme="light"]{ --turn:#c4483f;
    }
    html[data-theme="dark"]{ --turn:#ef756d;
    }
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    .weekly-hero { display:grid; grid-template-columns:minmax(0,1.45fr) minmax(15rem,.55fr);
      gap:1.5rem 2.6rem; align-items:end; margin:2.35rem 0 1.7rem; }
    .weekly-kicker { margin:0 0 .35rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--accent); }
    .weekly-hero .recap-title { margin:0; max-width:49rem;
      font-family:var(--font-display);
      font-size:var(--title-size); font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); }
    .weekly-range { margin:0 0 .25rem; color:var(--muted); text-align:right;
      font-family:var(--font-mono); font-size:.75rem; line-height:calc(1.65 + var(--lead, 0)); }
    .weekly-mark { display:flex; justify-content:flex-end; gap:4px; height:7px; margin:.75rem 0 0; }
    .weekly-mark span { width:2.7rem; background:var(--accent); border-radius:99px; }
    .weekly-mark span:nth-child(2) { width:1.7rem; background:var(--signal); border-radius:99px; }
    .weekly-mark span:nth-child(3) { width:.9rem; background:var(--warm); border-radius:99px; }
    .intro { display:grid; grid-template-columns:minmax(16rem,.75fr) minmax(0,1.25fr);
      gap:1.5rem 2.4rem; padding:1.5rem; margin:0 0 1.6rem;
      border:1px solid var(--border); border-radius:8px; background:var(--card); font-size:1rem;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.01); }
    .intro .tldr { grid-column:1; grid-row:1 / span 8; margin:0; padding:0; border:0; }
    .intro > p { grid-column:2; margin:0 0 .8rem; line-height:calc(1.64 + var(--lead, 0)); }
    .intro > p:last-child { margin-bottom: 0; }
    .tldr-label { font-family:var(--font-mono); font-size: .8125rem;
      font-weight:700; letter-spacing: 0; text-transform: none; color:var(--label); }
    .tldr ul { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.62rem; }
    .tldr li { position:relative; padding-left:1rem; font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); }
    .tldr li::before { content:""; position:absolute; left:0; top:.45rem; width:6px; height:6px;
      border-radius:50%; background:var(--warm); }

    /* Weekly Focus Widget */
    .weekly-focus-widget {
      margin: 0 0 1.6rem;
      padding: 1.25rem;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 8px;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.01);
    }
    .focus-bar {
      display: flex;
      height: 8px;
      border-radius: 99px;
      overflow: hidden;
      background: var(--border);
      margin-bottom: 1rem;
    }
    .focus-segment {
      height: 100%;
      transition: opacity 0.15s ease;
    }
    .focus-segment:hover {
      opacity: 0.85;
    }
    .focus-legend {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 1.25rem;
    }
    .legend-item {
      display: flex;
      align-items: center;
      gap: 0.45rem;
      text-decoration: none;
      color: var(--fg);
      font-size: .8125rem;
      transition: color 0.15s ease;
    }
    .legend-item:hover {
      color: var(--accent);
    }
    .legend-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      flex-shrink: 0;
    }
    .legend-name {
      font-weight: 500;
    }
    .legend-count {
      color: var(--muted);
      font-family: var(--font-mono);
      font-size: .75rem;
      white-space: nowrap;
    }

    /* Sticky Category/View Mode Navigation Bar */
    .toc {
      position: sticky;
      top: var(--site-bar-offset, 0px);
      z-index: 80;
      background: var(--bg-glass, rgba(245, 247, 250, 0.9));
      backdrop-filter: blur(12px);
      -webkit-backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
      margin: 1.5rem 0 2rem;
      padding: 0.5rem 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
    }
    html[data-theme="dark"] .toc {
      background: var(--bg-glass, rgba(17, 21, 28, 0.9));
    }
    .toc-links {
      display: flex;
      gap: 0.5rem;
      overflow-x: auto;
      scrollbar-width: none;
      -webkit-overflow-scrolling: touch;
      padding-bottom: 2px;
    }
    .toc-links::-webkit-scrollbar {
      display: none;
    }
    .toc a {
      font-family: var(--font-mono);
      font-size: .75rem;
      text-decoration: none;
      color: var(--muted);
      padding: 0.35rem 0.65rem;
      border: 1px solid transparent;
      border-radius: 999px;
      white-space: nowrap;
      transition: all 0.15s ease;
    }
    .toc a:hover, .toc a.active {
      color: var(--accent);
      background: var(--week-wash);
      border-color: color-mix(in srgb, var(--accent) 20%, transparent);
    }
    .view-mode-selector {
      display: inline-flex;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 2px;
      flex-shrink: 0;
    }
    .view-btn {
      font-family: var(--font-mono);
      font-size: .75rem;
      padding: 0.3rem 0.65rem;
      border: none;
      border-radius: 999px;
      background: transparent;
      color: var(--muted);
      cursor: pointer;
      transition: all 0.12s ease;
    }
    .view-btn.active {
      background: var(--accent);
      color: var(--on-accent);
    }
    @media (pointer: coarse) { .view-btn { border-block:8px solid transparent; margin-block:-8px; background-clip:padding-box; } }

    .cat { position:relative; margin-bottom:4rem; padding-left:1.4rem; scroll-margin-top:4rem; }
    .cat::before { content:""; position:absolute; left:0; top:.1rem; bottom:0; width:4px; border-radius:2px; background:var(--accent); }
    .cat:nth-of-type(3n+1)::before { background:var(--signal); }
    .cat:nth-of-type(3n+2)::before { background:var(--warm); }
    .cat h2 { margin:0; padding:0 0 .8rem; border-bottom:1px solid var(--border);
      font-family:var(--font-display); font-size:calc(1.85rem * var(--display-scale, 1)); line-height:max(1, var(--lead-floor, 0)); }
    .cat h2 .count { display:block; margin-top:.45rem;
      font-family:var(--font-mono); font-size:.75rem; font-weight:400; color:var(--muted); }
    .cat-summary { margin:.85rem 0 .2rem; max-width:48rem; color:var(--fg); font-size:1rem; line-height:calc(1.58 + var(--lead, 0)); }
    
    .articles { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1.5rem; }
    article { display:flex; flex-direction:column; justify-content:space-between; padding:1.25rem;
      border:1px solid var(--border); border-radius:8px; background:var(--card);
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.02); transition: all 0.2s cubic-bezier(0.4, 0, 0.2, 1); }
    article:hover { transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0, 0, 0, 0.05);
      border-color: color-mix(in srgb, var(--accent) 30%, var(--border)); }
    article h3 { margin:0 0 .5rem; font-family:var(--font-display);
      font-size:1.15rem; line-height:calc(1.25 + var(--lead, 0)); font-weight:600; }
    article h3 a { text-decoration: none; color: var(--fg); transition: color 0.15s ease; }
    article h3 a:hover { color:var(--accent); }
    .art-meta { display:flex; flex-wrap:wrap; gap:.5rem; align-items:center; margin:0 0 .75rem; }
    .badge { display:inline-flex; align-items:center; padding:0.15rem 0.45rem; border:1px solid var(--border);
      border-radius:4px; background:var(--week-wash); color:var(--muted);
      font-family:var(--font-mono); font-size:.75rem; font-weight:500; }
    .art-summary { margin:0; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); color:var(--fg); flex-grow:1; }
    .art-brief { margin:.45rem 0 0; border:0; border-radius:0; overflow:visible; } .art-brief > summary { display:inline-flex; justify-content:flex-start; gap:.25rem; padding:.1rem 0; border:0; font-size:.8125rem; font-weight:600; color:var(--accent); } @media (pointer: coarse) { .art-brief > summary { border-block:10px solid transparent; margin-block:-10px; background-clip:padding-box; } } .art-brief > summary:hover { background:none; text-decoration:underline; text-underline-offset:3px; } .art-brief[open] > summary { border-bottom:0; } .art-brief > summary::after { width:.85em; height:.85em; } .art-brief > p { margin:.45rem 0 0; padding:.6rem .85rem; border-left:2px solid var(--accent); border-radius:0 8px 8px 0; background:color-mix(in srgb, var(--fg) 4%, transparent); font-size:.9375rem; line-height:1.7; color:var(--fg); }
    .playbook-takeaway { margin: 1rem 0 0; padding: 1rem; border: 1px solid var(--border);
      border: 1px solid var(--border); border-radius: 6px; background: var(--week-wash);
      box-shadow: 0 2px 6px rgba(0, 0, 0, 0.02); transition: transform 0.2s ease, box-shadow 0.2s ease; }
    .playbook-takeaway:hover { transform: translateY(-1px); box-shadow: 0 4px 12px rgba(0, 0, 0, 0.04); }
    .playbook-label { display: flex; align-items: center; gap: 0.35rem; margin: 0 0 0.75rem;
      font-family: var(--font-mono); font-size: .8125rem; font-weight: 700;
      letter-spacing: 0; text-transform: none; color: var(--label); }
    .playbook-takeaway p { margin: 0 0 0.65rem; font-size: .9375rem; line-height: calc(1.55 + var(--lead, 0)); }
    .playbook-takeaway p:last-of-type { margin-bottom: 0.75rem; }
    .playbook-takeaway p span:not(.ico) { display: block; margin-bottom: 0.2rem;
      font-family: var(--font-mono); font-size: .8125rem; font-weight: 700;
      letter-spacing: 0; text-transform: none; color: var(--muted); }
    .playbook-apply { padding: 0.6rem 0.75rem; border: 1px solid var(--border); border-radius: 4px;
      background: var(--card); font-size: .9375rem !important; }
    .playbook-apply span { color: var(--accent) !important; }
    .playbook-links { display: flex; justify-content: space-between; align-items: center; margin-top: 0.75rem;
      padding-top: 0.6rem; border-top: 1px solid var(--border); font-size: .75rem; }
    .playbook-links span { display: inline !important; margin: 0 !important; font-family: var(--font-mono);
      font-size: .8125rem; font-weight: 700; text-transform: none; color: var(--muted); }
    .playbook-links a { font-family: var(--font-mono); font-size: .75rem;
      text-decoration: none; font-weight: 600; }
    .weekly-close { display:flex; align-items:center; gap:.8rem; margin:3rem 0 .6rem;
      font-family:var(--font-mono); font-size: .8125rem; color:var(--accent);
      letter-spacing: 0; text-transform: none; }
    .weekly-close::before, .weekly-close::after { content: ""; height: 1px; flex: 1; background: var(--border); }
    .subscribe-cta { border:0; border: 1px solid var(--border); border-radius: 12px;
      background:var(--week-wash); color:var(--week-ink); }

    .art-toggle-btn { display: none; }

    /* Scan Mode overrides */
    .scan-mode .articles { grid-template-columns: 1fr; gap: 0.75rem; }
    .scan-mode article { flex-direction: row; align-items: center; justify-content: space-between;
      gap: 1.5rem; padding: 0.75rem 1rem; min-height: auto; }
    .scan-mode article h3 { margin: 0; font-size: 1rem; line-height: calc(1.3 + var(--lead, 0)); flex: 1; }
    .scan-mode article .art-meta { margin: 0; flex-shrink: 0; }
    .scan-mode article .art-summary,
    .scan-mode article .art-brief,
    .scan-mode article .art-do,
    .scan-mode article .art-topic,
    .scan-mode article .playbook-takeaway { display: none; width: 100%; margin-top: 0.75rem; }
    .scan-mode .art-toggle-btn { display: inline-flex; align-items: center;
      font-family: var(--font-mono); font-size: .75rem; padding: .12rem .35rem;
      border: 1px solid var(--border); border-radius: 3px; background: transparent; cursor: pointer; }
    .scan-mode .art-toggle-btn:hover { border-color: var(--accent); color: var(--accent); }
    
    /* Expanded article in scan mode */
    .scan-mode article.expanded { flex-direction: column; align-items: flex-start; }
    .scan-mode article.expanded h3 { width: 100%; margin-bottom: 0.5rem; }
    .scan-mode article.expanded .art-meta { margin-bottom: 0.75rem; }
    .scan-mode article.expanded .art-summary { display: block; }
    .scan-mode article.expanded .art-brief,
    .scan-mode article.expanded .art-do,
    .scan-mode article.expanded .art-topic { display: block; }
    .scan-mode article.expanded .playbook-takeaway { display: block; }

    @media (max-width:560px) {
      main { padding-left:1rem; padding-right:1rem; }
      .weekly-hero { grid-template-columns:1fr; gap:.85rem; margin-top:1.75rem; }
      .weekly-range { text-align:left; }
      .weekly-mark { justify-content:flex-start; }
      .intro { grid-template-columns:1fr; gap:1.1rem; }
      .intro .tldr, .intro > p { grid-column:1; grid-row:auto; }
      .toc { flex-direction: column; align-items: stretch; gap: 0.75rem; padding: 0.5rem 0; }
      .toc-links { width: 100%; overflow-x: auto; -webkit-overflow-scrolling: touch; scrollbar-width: none;
        padding-bottom: 2px; -webkit-mask-image: linear-gradient(to right, black 85%, transparent 100%);
        mask-image: linear-gradient(to right, black 85%, transparent 100%); }
      .toc-links::-webkit-scrollbar { display: none; }
      .view-mode-selector { align-self: flex-start; }
      .cat { padding-left:1rem; }
      .articles { grid-template-columns:1fr; }
    }
    /* A mouse cannot swipe: show the chapter strip's scrollbar. */
    @media (pointer:fine) {
      .toc-links { scrollbar-width: thin; scrollbar-color: var(--border) transparent; padding-bottom: 4px; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
""" + RECAP_READABLE_CSS

WEEKLY_RECAP_JS = """
  const btnDetailed = document.getElementById('toggle-detailed');
  const btnScan = document.getElementById('toggle-scan');
  const recapEl = document.getElementById('recap');

  if (btnDetailed && btnScan && recapEl) {
    function setMode(mode) {
      if (mode === 'scan') {
        recapEl.classList.add('scan-mode');
        btnScan.classList.add('active');
        btnDetailed.classList.remove('active');
        localStorage.setItem('weekly_view_mode', 'scan');
      } else {
        recapEl.classList.remove('scan-mode');
        btnDetailed.classList.add('active');
        btnScan.classList.remove('active');
        localStorage.setItem('weekly_view_mode', 'detailed');
      }
    }

    btnDetailed.addEventListener('click', () => setMode('detailed'));
    btnScan.addEventListener('click', () => setMode('scan'));

    const saved = localStorage.getItem('weekly_view_mode');
    if (saved === 'scan') {
      setMode('scan');
    }
  }

  if (recapEl) {
    recapEl.addEventListener('click', function (e) {
      const btn = e.target.closest('.art-toggle-btn');
      if (!btn) return;
      const article = btn.closest('article');
      if (!article) return;
      const isExpanded = article.classList.toggle('expanded');
      btn.textContent = isExpanded ? (btn.dataset.collapse || 'Collapse') : (btn.dataset.expand || 'Expand');
      btn.setAttribute('aria-expanded', isExpanded ? 'true' : 'false');
    });
  }

  function revealChip(a) {
    const strip = a.parentElement;
    const s = strip.getBoundingClientRect();
    const r = a.getBoundingClientRect();
    if (r.left < s.left || r.width > s.width) strip.scrollLeft += r.left - s.left - 8;
    else if (r.right > s.right) strip.scrollLeft += r.right - s.right + 8;
  }
  const tocStrip = document.querySelector('.toc-links');
  if (tocStrip) {
    tocStrip.addEventListener('focusin', (e) => {
      if (e.target.matches('a')) revealChip(e.target);
    });
  }

  if (window.IntersectionObserver) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(entry => {
        if (entry.isIntersecting) {
          const id = entry.target.getAttribute('id');
          document.querySelectorAll('.toc-links a').forEach(a => {
            if (a.getAttribute('href') === '#' + id) {
              a.classList.add('active');
              revealChip(a);
            } else {
              a.classList.remove('active');
            }
          });
        }
      });
    }, {
      rootMargin: '-10% 0px -75% 0px'
    });

    document.querySelectorAll('section.cat').forEach(section => {
      observer.observe(section);
    });
  }
"""


def render_focus_widget(recap: dict, locale: str = "en") -> str:
    copy = recap_copy(locale)
    cats = [c for c in recap.get("categories") or [] if isinstance(c, dict)]
    total = sum(len(c.get("articles") or []) for c in cats)
    if total == 0:
        return ""
    colors = ['var(--accent)', 'var(--signal)', 'var(--warm)', 'var(--turn)', 'var(--muted)']
    bar_segments = []
    legend_items = []
    for idx, c in enumerate(cats):
        name = str(c.get("name") or "")
        slug = str(c.get("slug") or c.get("name") or "")
        count = len(c.get("articles") or [])
        pct = (count / total * 100) if total > 0 else 0
        color = colors[idx % len(colors)]
        bar_segments.append(
            f'<div class="focus-segment" style="width: {pct:.1f}%; background: {color};" '
            f'title="{escape(name)}: {escape(copy["focus_items"].format(n=count))}"></div>'
        )
        legend_items.append(
            f'<a href="#{escape(slug)}" class="legend-item">'
            f'<span class="legend-dot" style="background: {color};"></span>'
            f'<span class="legend-name">{escape(name)}</span>'
            f'<span class="legend-count">{count} ({round(pct)}%)</span>'
            f'</a>'
        )
    return (
        f'<div class="weekly-focus-widget">'
        f'<div class="focus-bar">{"".join(bar_segments)}</div>'
        f'<div class="focus-legend">{"".join(legend_items)}</div>'
        f'</div>'
    )


def weekly_hero(recap: dict, locale: str = "en") -> str:
    copy = recap_copy(locale)
    cats = recap.get("categories") or []
    total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
    week = str(recap.get("week") or "")
    start = str(recap.get("start") or "")
    end = str(recap.get("end") or "")
    return (
        '<section class="weekly-hero"><div>'
        f'<p class="weekly-kicker">{escape(copy["weekly_kicker"])}</p>'
        f'<h2 class="recap-title">{escape(copy["weekly_title"].format(n=len(cats)))}</h2>'
        '</div><div>'
        f'<p class="weekly-range">{escape(start)} → {escape(end)}<br>'
        f'{escape(copy["weekly_range"].format(week=week, total=total))}</p>'
        '<div class="weekly-mark" aria-hidden="true"><span></span><span></span><span></span></div>'
        '</div></section>'
    )




def render_weekly_pages(
    base_url: str,
    story_sids: set[str] | None = None,
    playbook_index: dict[str, dict] | None = None,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[str]:
    recaps = load_recaps(WEEKLY_DIR, WEEK_FILE_RE, "week")
    out_dir = WEB_DIR / "weekly"
    archive_options = [
        (f"/weekly/{r['week']}", f"{r['week']} · {squeeze(r.get('title'))}") for r in recaps
    ]
    ids = []

    def build(recap: dict, canonical: str, trail: list[tuple[str, str]]) -> str:
        week = str(recap["week"])
        source_path = f"/weekly/{week}"
        cats = recap.get("categories") or []
        total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
        start = str(recap.get("start") or "")
        end = str(recap.get("end") or "")
        title = squeeze(recap.get("title")) or f"Weekly recap — {week}"
        description = recap_description(recap)
        published = iso_or_none(recap.get("generated_at"))
        og_rel = og_cards.ensure(
            "weekly",
            week,
            kicker="Weekly pattern report",
            title=title,
            stats=f"{total} articles · {len(cats)} categories",
            dateline=og_week_dateline(week, start, end),
            dek=og_dek(recap),
        )
        return render_page(
            title=title,
            description=description,
            canonical=canonical,
            published=published,
            h1="Weekly recap",
            meta_line=meta_line_for(recap),
            json_href=f"/api/weekly?week={week}",
            archive=render_archive_select(archive_options, f"/weekly/{week}", "Week"),
            recap_title=squeeze(recap.get("title")) or week,
            recap_range="",
            title_html=weekly_hero(recap),
            intro_html=render_intro(recap, "The week in signals") + render_focus_widget(recap),
            body_html=render_video(recap, "weekly")
            + render_categories(
                recap,
                "weekly-link",
                story_sids,
                playbook_index=playbook_index,
                playbook_cap=5,
            )
            + '<p class="weekly-close">The week, resolved into patterns</p>'
            + subscribe_cta_html(
                "weekly_end",
                "Get next week’s recap by email.",
                "Plus the daily brief every day.",
            ),
            image=f"{base_url}{og_rel}" if og_rel else "",
            json_ld=[
                article_node(
                    type_="NewsArticle",
                    title=title,
                    description=description,
                    canonical=canonical,
                    published=published,
                    base_url=base_url,
                ),
                breadcrumb_node(base_url, trail),
            ],
            extra_js=WEEKLY_RECAP_JS,
            extra_css=WEEKLY_RECAP_CSS,
            alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
            language_links=language_links_for_path(source_path, i18n_pages),
        )

    for recap in recaps:
        week = str(recap["week"])
        html = build(
            recap,
            f"{base_url}/weekly/{week}",
            [("Home", "/"), ("Weekly recap", "/weekly"), (week, f"/weekly/{week}")],
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{week}.html").write_text(html, encoding="utf-8")
        ids.append(week)
    # Pre-rendered latest edition for the bare /weekly URL (see render_daily_pages).
    if recaps:
        html = build(
            recaps[0],
            f"{base_url}/weekly",
            [("Home", "/"), ("Weekly recap", "/weekly")],
        )
        (out_dir / "index.html").write_text(html, encoding="utf-8")
    prune_orphans(out_dir, WEEK_HTML_RE, {f"{i}.html" for i in ids})
    return ids


def story_dt(rec: dict) -> datetime:
    dt = parse_dt(rec.get("published")) or parse_dt(rec.get("first_seen"))
    return dt or datetime.fromtimestamp(0, tz=timezone.utc)


def fmt_story_date(dt: datetime) -> str:
    return f"{dt.strftime('%b')} {dt.day}, {dt.year}"


def source_domain(url: str) -> str:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        host = ""
    return host.removeprefix("www.") or "the source"


def is_on_topic(rec: dict, storyline_sids) -> bool:
    """Whether a story deserves an indexable permalink (see AI_TERMS docstring).

    Conservative: index unless the page shows no AI/platform signal at all and
    isn't a release/paper/research item or part of a storyline.
    """
    if str(rec.get("type") or "").lower() in ON_TOPIC_TYPES:
        return True
    if str(rec.get("sid") or "") in storyline_sids:
        return True
    if rec.get("matched_topics"):
        return True
    haystack = " ".join(
        str(rec.get(f) or "")
        for f in ("title", "summary", "summary_1line", "why_it_matters")
    ).lower()
    return any(term in haystack for term in AI_TERMS)


GITHUB_RELEASE_RE = re.compile(r"^https?://github\.com/([^/]+/[^/]+)/releases/", re.IGNORECASE)


def release_project(rec: dict) -> str:
    """The GitHub repository a release belongs to, "" for any other story."""
    if str(rec.get("type") or "").lower() != "release":
        return ""
    match = GITHUB_RELEASE_RE.match(str(rec.get("url") or ""))
    return match.group(1).lower() if match else ""


@dataclass(frozen=True)
class StoryIndex:
    """What a story page reads about the other stories, computed once per render."""

    storyline_of: dict[str, tuple]
    by_storyline: dict[str, tuple[dict, ...]]  # members by slug, newest first
    by_project: dict[str, tuple[dict, ...]]  # releases by repository, newest first

    @classmethod
    def build(cls, stories: dict[str, dict], storyline_of: dict[str, tuple] | None = None) -> "StoryIndex":
        storyline_of = storyline_of or {}
        by_storyline: dict[str, list[dict]] = {}
        by_project: dict[str, list[dict]] = {}
        for item in sorted(stories.values(), key=story_dt, reverse=True):
            slug = (storyline_of.get(str(item.get("sid") or "")) or (None,))[0]
            if slug:
                by_storyline.setdefault(slug, []).append(item)
            project = release_project(item)
            if project:
                by_project.setdefault(project, []).append(item)
        return cls(
            storyline_of=storyline_of,
            by_storyline={slug: tuple(found) for slug, found in by_storyline.items()},
            by_project={project: tuple(found) for project, found in by_project.items()},
        )


def earlier_stories(rec: dict, index: StoryIndex) -> tuple[str, list[dict]]:
    """``(heading, stories)`` of what came before this story, newest first.

    Only a storyline the story belongs to, or the same project's releases,
    counts. A shared title word does not: it linked unrelated stories on most
    pages. Looking backward keeps rendered pages stable as new stories arrive.
    """
    slug = (index.storyline_of.get(str(rec.get("sid") or "")) or (None,))[0]
    if slug:
        heading, found = "Earlier in this storyline", index.by_storyline.get(slug, ())
    else:
        heading, found = "Earlier releases of this project", index.by_project.get(release_project(rec), ())
    cutoff = story_dt(rec)
    earlier = [other for other in found if other.get("sid") != rec.get("sid") and story_dt(other) <= cutoff]
    return heading, earlier[:EARLIER_STORIES_MAX]


WATCH_ASSET_VERSION = "20261110-watch"
_WATCH_ENTITIES: list[dict] | None = None


def story_watch_html(rec: dict) -> str:
    """Watch-chip slot for a story that is news about a watchable entity.

    The slot is empty and hidden; web/watchlist.js fills it with one chip per
    entity and the email-alert offer (docs/product-specs/watchlist.md). Stories
    that match nothing get no slot, so their pages never load the script.
    """
    global _WATCH_ENTITIES
    if _WATCH_ENTITIES is None:
        try:
            _WATCH_ENTITIES = watch_entities.load_entities()[0]
        except Exception:
            _WATCH_ENTITIES = []
    title = squeeze(rec.get("title"))
    source = squeeze(rec.get("source"))
    if not watch_entities.match_entities(title, source, _WATCH_ENTITIES):
        return ""
    return (
        f'<link rel="stylesheet" href="/watchlist.css?v={WATCH_ASSET_VERSION}" />'
        '<section class="watch-box" aria-label="Watch these topics" data-watch-context="story" '
        f'data-watch-title="{escape(title)}" data-watch-source="{escape(source)}" hidden></section>'
        f'<script defer src="/watchlist.js?v={WATCH_ASSET_VERSION}"></script>'
    )


def render_story_body(rec: dict, index: StoryIndex, learn: Sequence[topic_links.Link] = ()) -> str:
    parts = []
    context_parts = []
    storyline_of = index.storyline_of
    url = str(rec.get("url") or "")
    why = story_why(rec)
    if why:
        context_parts.append(
            '<section class="story-context-item"><p class="tldr-label">Why it matters</p>'
            f"<p>{escape(why)}</p></section>"
        )


    # Up-link to the storyline this story belongs to. The richest context for a
    # member story lives one hop away in its timeline; surfacing it turns an
    # otherwise-thin permalink into an entry point to the memory layer.
    member = storyline_of.get(str(rec.get("sid") or ""))
    if member:
        slug, label = member
        context_parts.append(
            '<section class="story-context-item story-thread"><p class="tldr-label">Continues in</p>'
            f'<p><a class="primary" href="/storyline/{escape(slug)}">'
            f"{escape(label)} — open the evidence trace →</a></p></section>"
        )

    img = str(rec.get("image_url") or "")
    image_path = urlsplit(img).path.casefold() if img else ""
    is_source_logo = "/logo/" in image_path or Path(image_path).stem.startswith("logo")
    img_html = (
        f'<img class="story-img" src="{escape(img)}" alt="" loading="lazy" '
        'onerror="this.remove()" />'
        if img.startswith(("http://", "https://")) and not is_source_logo
        else ""
    )
    highlights = [squeeze(h) for h in rec.get("release_highlights") or [] if squeeze(h)]
    # Release summaries are built from the same changelog bullets as the
    # highlights, so showing both would duplicate the page.
    summary = "" if highlights else story_brief(rec)
    if summary:
        parts.append(
            '<div class="story-lead"><div><p class="tldr-label">In brief</p>'
            f'<p class="story-summary">{escape(summary)}</p></div>{img_html}</div>'
        )

    elif img_html:
        parts.append(f'<div class="story-lead">{img_html}</div>')

    if learn:
        parts.append(
            '<div class="tldr" style="margin-top:1.2rem"><p class="tldr-label">Know-how that builds on this</p>'
            f"<ul>{topic_link_items(learn)}</ul></div>"
        )

    if context_parts:
        parts.append(f'<div class="story-context-grid">{"".join(context_parts)}</div>')

    # Framing line for a story with no real body content and no storyline
    # context box above — guarantees the page explains itself and points out to
    # the source instead of rendering a bare title + buttons shell.
    if not (why or highlights or summary or member):
        when = fmt_story_date(story_dt(rec))
        when_bit = f", published {escape(when)}" if when else ""
        parts.append(
            f'<p class="story-framing">A brief from <strong>'
            f"{escape(source_label(rec, url))}</strong>{when_bit}. "
            "Open the original below for the full text.</p>"
        )


    if highlights:
        items = "".join(f"<li>{escape(h)}</li>" for h in highlights)
        parts.append(
            '<div class="tldr"><p class="tldr-label">Release highlights</p>'
            f"<ul>{items}</ul></div>"
        )


    topics = [squeeze(t) for t in rec.get("matched_topics") or [] if squeeze(t)]
    if topics:
        chips = "".join(f'<span class="badge">{escape(t)}</span>' for t in topics)
        parts.append(
            '<div class="story-topics"><span class="tldr-label">Feed lens</span>'
            f'<div class="chips">{chips}</div></div>'
        )

    actions = [
        f'<a class="primary" href="{escape(url)}" target="_blank" rel="noopener" '
        f'data-track="story-source">Read the original at {escape(source_domain(url))} →</a>',
    ]
    day = story_dt(rec).date().isoformat()
    if (DAILY_DIR / f"{day}.json").is_file():
        actions.append(f'<a href="/daily/{day}">Read that day’s brief</a>')
    parts.append(
        '<div class="story-source-gate"><p class="tldr-label">Continue reading</p>'
        f'<div class="story-actions">{"".join(actions)}</div></div>'
    )

    parts.append(story_watch_html(rec))

    covered = [c for c in rec.get("also_covered") or [] if isinstance(c, dict)]
    if covered:
        rows = []
        for c in covered:
            href = safe_http_url(c.get("url"))
            src = squeeze(c.get("source")) and source_labels.item_source_name(c)
            label = squeeze(c.get("title")) or src or href
            suffix = f' <span class="muted">({escape(src)})</span>' if src else ""
            rows.append(
                f'<li><a href="{escape(href)}" target="_blank" rel="noopener" data-track="story-covered">'
                f"{escape(label)}</a>{suffix}</li>"
            )

        parts.append(
            '<div class="covered"><p class="tldr-label">Also covered by</p>'
            f'<ul>{"".join(rows)}</ul></div>'
        )

    heading, earlier = earlier_stories(rec, index)
    if earlier:
        cards = []
        for other in earlier:
            meta = []
            if other.get("source"):
                meta.append(f'<span class="badge">{escape(source_labels.item_source_name(other))}</span>')
            meta.append(f'<span class="badge">{escape(fmt_story_date(story_dt(other)))}</span>')
            cards.append(
                '<article>'
                f'<h3><a href="/story/{escape(str(other.get("sid")))}" data-track="story-related">'
                f'{escape(squeeze(other.get("title")) or "Untitled")}</a></h3>'
                f'<div class="art-meta">{"".join(meta)}</div></article>'
            )

        parts.append(
            f'<section class="cat story-related"><h2>{heading} '
            f'<span class="count">{len(cards)} item{"" if len(cards) == 1 else "s"}</span></h2>'
            f'<div class="articles">{"".join(cards)}</div></section>'
        )

    parts.append(
        subscribe_cta_html(
            "story_end",
            "Want the important AI updates without checking back?",
            "Get the daily brief and weekly recap by email.",
        )
    )
    return "".join(parts)


STORY_PAGE_CSS = """\
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    .story-hero { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:1rem 2rem;
      align-items:end; margin:2.35rem 0 1.7rem; padding-bottom:1.5rem; border-bottom:1px solid var(--border); }
    .story-hero-copy { min-width:0; }
    .story-kicker { margin:0 0 .4rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--accent); }
    .story-hero .recap-title { margin:0; max-width:49rem;
      font-family:var(--font-display);
      font-size:var(--title-size); font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); }
    .story-hero .recap-title a { color:var(--fg); }
    .story-hero .recap-title a:hover { color:var(--accent); text-decoration:none; }
    .story-origin { align-self:end; max-width:15rem; margin:0; text-align:right;
      font-family:var(--font-mono); font-size:.75rem; line-height:calc(1.6 + var(--lead, 0)); color:var(--muted); }
    .story-origin strong { display:block; color:var(--fg); font-size:.75rem; }
    .story-lead { display:grid; grid-template-columns:minmax(0,1fr) 220px; gap:1.5rem;
      align-items:center; margin:0; padding:1.55rem 0; border:0; border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); background:transparent; }
    .story-summary { max-width:43rem; font-size:1.16rem; line-height:calc(1.62 + var(--lead, 0)); letter-spacing:calc(-.01em * var(--tight, 1)); }
    .story-img { width:220px; height:145px; border:0; border-radius:2px;
      object-fit:contain; background:var(--card); }
    .tldr-label { font-family:var(--font-mono); font-size: .8125rem;
      font-weight:700; letter-spacing: 0; text-transform: none; color:var(--label); }
    .story-context-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr));
      gap:0; border-bottom:1px solid var(--border); }
    .story-context-item { padding:1.15rem 1.25rem 1.25rem 0; }
    .story-context-item:only-child { grid-column:1 / -1; }
    .story-context-item + .story-context-item { padding-left:1.25rem; border-left:1px solid var(--border); }
    .story-context-item p { margin:.4rem 0 0; font-size:.9375rem; line-height:calc(1.58 + var(--lead, 0)); }
    .story-thread { background:var(--story-wash); color:var(--story-ink); padding-right:1.25rem; }
    .story-thread a { font-weight:650; text-decoration:none; }
    .story-topics { display:flex; align-items:center; gap:1rem; padding:.85rem 0;
      border-bottom:1px solid var(--border); }
    .story-topics .tldr-label { color:var(--muted); flex:none; }
    .chips { margin:0; gap:.75rem; }
    .chips .badge { padding:0; border:0; border-radius: var(--radius-control); background:transparent;
      font-family:var(--font-mono); font-size:.75rem; color:var(--muted); }
    .story-source-gate { margin:1.5rem 0 2.3rem; padding:1rem 0 0; }
    .story-actions { display:flex; flex-wrap:wrap; gap:.55rem; margin:.65rem 0 0; }
    .story-actions a, .story-actions button { min-height:44px; padding:.5rem .85rem;
      border:1px solid var(--border); border-radius:3px; background:transparent; font-size:.875rem; }
    .story-actions a.primary { border-color:var(--accent); background:var(--story-wash);
      color:var(--accent); font-weight:700; }
    .covered { padding:1rem 0; border-top:1px solid var(--border); border-bottom:1px solid var(--border); }
    .story-related { margin-top:2.5rem; }
    .story-related h2 { padding-bottom:.75rem; border-bottom:1px solid var(--border);
      font-family:var(--font-display); font-size:1.45rem; }
    .story-related .articles { gap:0; }
    .story-related article { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:center;
      gap:1rem; padding:.9rem 0; border:0; border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); background:transparent; box-shadow:none; }
    .story-related article h3 { margin:0; font-family:var(--font-display);
      font-size:1.05rem; }
    .story-related .art-meta { margin:0; }
    .story-related .badge { padding:0; border:0; border-radius: var(--radius-control); background:transparent;
      font-family:var(--font-mono); font-size:.75rem; color:var(--muted); }
    @media (max-width:560px) {
      main { padding-left:1rem; padding-right:1rem; }
      .story-hero { grid-template-columns:1fr; margin-top:1.75rem; }
      .story-origin { text-align:left; max-width:none; }
      .story-lead { grid-template-columns:1fr; gap:1rem; }
      .story-img { width:100%; height:auto; max-height:220px; }
      .story-context-grid { grid-template-columns:1fr; }
      .story-context-item, .story-context-item + .story-context-item { padding:1rem 0;
        border-left:0; border-top:1px solid var(--border); }
      .story-thread { margin:0 -1rem; padding-left:1rem !important; padding-right:1rem !important; }
      .story-topics { align-items:flex-start; }
      .story-related article { grid-template-columns:1fr; gap:.35rem; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
"""


def story_hero(rec: dict) -> str:
    url = str(rec.get("url") or "")
    title = squeeze(rec.get("title")) or "Untitled"
    source = source_label(rec, url)
    return (
        '<section class="story-hero"><div class="story-hero-copy">'
        '<p class="story-kicker">Source brief</p>'
        f'<h2 class="recap-title story-title"><a href="{escape(safe_http_url(url))}" '
        f'target="_blank" rel="noopener">{escape(title)}</a></h2></div>'
        f'<p class="story-origin"><strong>{escape(source)}</strong>'
        f'{escape(fmt_story_date(story_dt(rec)))}<br>original source linked</p></section>'
    )




def story_words(rec: dict) -> int:
    """How many words of its own a story page shows, its headline aside."""
    highlights = [squeeze(h) for h in rec.get("release_highlights") or []]
    return len(" ".join([story_why(rec), *(highlights or [story_brief(rec)])]).split())


def cited_stories(links: topic_links.TopicLinks, storylines: dict[str, set[str]]) -> set[str]:
    """The stories another page of the site builds on: a daily or weekly recap,
    a topic, a Playbook card or a Foundations concept (``links``), or one of
    ``storylines``, the member sids of the active narrated threads."""
    cited = set(links.stories).union(*storylines.values())
    for directory, file_re in ((DAILY_DIR, DATE_FILE_RE), (WEEKLY_DIR, WEEK_FILE_RE)):
        for path in directory.glob("*.json"):
            recap = load_json(path) if file_re.match(path.name) else None
            for category in (recap or {}).get("categories") or []:
                cited.update(story_sid(a["url"]) for a in category.get("articles") or [] if a.get("url"))
    return cited


def render_story_pages(
    base_url: str,
    stories: dict[str, dict],
    storyline_of: dict[str, tuple] | None = None,
    i18n_pages: dict[str, list[dict]] | None = None,
    links: topic_links.TopicLinks = topic_links.TopicLinks(),
    cited: set[str] = frozenset(),
) -> tuple[list[tuple[str, str | None]], int]:
    """Render web/story/<sid>.html for every stored story.

    Every story still gets a page (so shared links keep resolving), but an
    off-topic story, and one that is not in ``cited`` and holds fewer than
    ``STORY_INDEX_MIN_WORDS`` words of its own, is rendered with
    robots=noindex,follow and excluded from the returned sitemap list: a search
    engine that finds thousands of near-empty pages ranks the full ones lower.
    ``storyline_of`` maps a member
    sid to its ``(slug, label)``; membership keeps a story on-topic and threads
    the up-link/related boost. Returns (sitemap_entries, noindexed_count) where
    sitemap_entries are (sid, lastmod) pairs newest first.
    """
    out_dir = WEB_DIR / "story"
    storyline_of = storyline_of or {}
    sitemap_entries: list[tuple[str, str | None]] = []
    written: set[str] = set()
    noindexed = 0
    ordered = sorted(stories.values(), key=story_dt, reverse=True)
    index = StoryIndex.build(stories, storyline_of)
    for rec in ordered:
        sid = str(rec.get("sid") or "")
        url = str(rec.get("url") or "")
        title = squeeze(rec.get("title"))
        if not SID_HTML_RE.match(f"{sid}.html") or not title or not url:
            continue
        canonical = f"{base_url}/story/{sid}"
        source_path = f"/story/{sid}"
        published_dt = parse_dt(rec.get("published"))
        published = published_dt.isoformat() if published_dt else None
        source = squeeze(rec.get("source"))
        kind = squeeze(rec.get("type"))
        member = storyline_of.get(sid)
        # A summary that just echoes the title is not real content (see
        # render_story_body): the meta/OG description never repeats the title.
        title_cf = title.casefold()
        # Description: first non-title-echo candidate, else a synthesized line so
        # the social/search snippet never just repeats the headline.
        desc_src = next(
            (
                c
                for c in (
                    story_brief(rec),
                    story_why(rec),
                )
                if c and c.casefold() != title_cf
            ),
            "",
        )
        if desc_src:
            description = clip(desc_src, 250)
        else:
            description = " · ".join(
                b for b in (source_label(rec, url), kind or "story", fmt_story_date(story_dt(rec))) if b
            ) + " — tracked on LLM Digest"
        meta_bits = [b for b in (source and gnews_source_badge_label(rec), fmt_story_date(story_dt(rec)), kind) if b]
        image = str(rec.get("image_url") or "")
        # An editor's citation says more than the keyword test.
        indexable = sid in cited or (is_on_topic(rec, storyline_of) and story_words(rec) >= STORY_INDEX_MIN_WORDS)
        if member:
            crumbs = [
                ("Home", "/"),
                ("Storylines", "/storylines"),
                (member[1], f"/storyline/{member[0]}"),
                (title, f"/story/{sid}"),
            ]
        else:
            crumbs = [("LLM Digest", "/"), (title, f"/story/{sid}")]
        html = render_page(
            title=title,
            description=description,
            canonical=canonical,
            published=published,
            h1="Story",
            meta_line=" · ".join(meta_bits),
            json_href="",
            archive="",
            recap_title="",  # replaced by linked title below
            recap_range="",
            intro_html="",
            body_html=render_story_body(rec, index, links.stories.get(sid, ())),
            image=image,
            robots="" if indexable else "noindex,follow",
            json_ld=[
                article_node(
                    type_="NewsArticle",
                    title=title,
                    description=description,
                    canonical=canonical,
                    published=published,
                    base_url=base_url,
                    image=image,
                    source_url=url,
                ),
                breadcrumb_node(base_url, crumbs),
            ],
            title_html=story_hero(rec),
            extra_css=STORY_PAGE_CSS,
            alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
            language_links=language_links_for_path(source_path, i18n_pages),
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{sid}.html").write_text(html, encoding="utf-8")
        written.add(f"{sid}.html")
        if indexable:
            sitemap_entries.append((sid, published_dt.date().isoformat() if published_dt else None))
        else:
            noindexed += 1
    prune_orphans(out_dir, SID_HTML_RE, written)
    return sitemap_entries, noindexed


def load_storyline_details() -> list[dict]:
    """Every per-slug storyline timeline file (never pruned; shared links live on).

    Excludes index.json and the agent/scout sidecar subdirectories.
    """
    details = []
    if not STORYLINES_DIR.is_dir():
        return details
    for path in sorted(STORYLINES_DIR.glob("*.json")):
        if path.name == "index.json" or not SLUG_RE.match(path.stem):
            continue
        data = load_json(path)
        if isinstance(data, dict) and data.get("slug") and data.get("days"):
            details.append(data)
    return details


def storyline_membership(details: list[dict]) -> dict[str, tuple]:
    """Map each member story sid -> ``(slug, label)`` of the storyline it's in.

    Keys double as the member-sid set (keeps members indexable in is_on_topic).
    First storyline wins if a story somehow appears in more than one.
    """
    out: dict[str, tuple] = {}
    for sl in details:
        slug = str(sl.get("slug") or "")
        if not slug:
            continue
        label = squeeze(sl.get("label")) or slug
        for day in sl.get("days") or []:
            for it in day.get("items") or []:
                sid = str(it.get("sid") or "")
                if sid and sid not in out:
                    out[sid] = (slug, label)
    return out


# Semantic tones for the storyline arc. Drive node/kicker colors and the rail.
# Mirrored in .agents/skills/storyline-editor (storyline_common.STORYLINE_TONES).
STORYLINE_TONES = ("launch", "rising", "turn", "now", "resolved", "alert", "neutral")


def _sl_short_date(value) -> str:
    """'Jun 10' style label from an ISO timestamp/date (empty on failure)."""
    pub = iso_or_none(value)
    if not pub:
        return ""
    d = datetime.fromisoformat(pub)
    return f"{d.strftime('%b')} {d.day}"


def _sl_date_range(items: list[dict]) -> str:
    """'Jun 10' / 'Jun 10–13' / 'Jun 30 – Jul 2' from a beat's items, ordered by
    real publish time (so day numbers and month rollovers sort correctly)."""
    dated = []
    for it in items:
        pub = iso_or_none(it.get("published"))
        if pub:
            dated.append(datetime.fromisoformat(pub))
    if not dated:
        return ""
    lo, hi = min(dated), max(dated)
    lo_lbl = f"{lo.strftime('%b')} {lo.day}"
    if lo.date() == hi.date():
        return lo_lbl
    if lo.month == hi.month:
        return f"{lo_lbl}–{hi.day}"
    return f"{lo_lbl} – {hi.strftime('%b')} {hi.day}"


def _sl_item_card(
    it: dict, story_sids: set[str], emphasize: bool = False
) -> str:
    """One source card revealed when a beat is expanded. Kept deliberately plain
    (title + source/date + note) — agent provenance lives in the beat meta line,
    not as per-card pills, so the spine stays clean. ``emphasize`` tints the
    pivotal turn beat's cards."""
    href = safe_http_url(it.get("url"))
    sid = story_sid(it.get("url")) if href != "#" else ""
    # Prefer the internal story permalink (hub -> spoke) when we have one.
    title_href = f"/story/{sid}" if sid and sid in story_sids else href
    attrs = "" if title_href.startswith("/") else ' target="_blank" rel="noopener"'
    meta = []
    if it.get("source"):
        meta.append(f'<span class="badge">{escape(str(it.get("source")))}</span>')
    short = _sl_short_date(it.get("published"))
    if short:
        meta.append(f'<span class="badge">{escape(short)}</span>')
    if it.get("sources") and len(it["sources"]) > 1:
        meta.append(f'<span class="badge">{len(it["sources"])} sources</span>')
    note = squeeze(it.get("editor_note")) or squeeze(it.get("summary_1line"))
    note_html = f'<p class="art-summary">{escape(note)}</p>' if note else ""
    cls = "sl-card sl-card-turn" if emphasize else "sl-card"
    return (
        f'<article class="{cls}">'
        f'<h3><a href="{escape(title_href)}"{attrs} data-track="storyline-link">'
        f'{escape(squeeze(it.get("title")) or "Untitled")}</a></h3>'
        f'<div class="art-meta">{"".join(meta)}</div>{note_html}</article>'
    )


def _sl_timeline_view(sl: dict, story_sids: set[str]) -> str:
    """Classic day-by-day timeline (the fallback view, and the un-narrated one)."""
    parts = []
    for i, day in enumerate(sl.get("days") or []):
        items = day.get("items") or []
        if not items:
            continue
        cards = "".join(_sl_item_card(it, story_sids) for it in items)
        parts.append(
            f'<section class="cat"><h2><span class="count">Day {i + 1}</span> '
            f'{escape(fmt_long_date(str(day.get("date") or "")))}</h2>'
            f'<div class="articles">{cards}</div></section>'
        )
    return "".join(parts)


def _sl_access_track(status: dict) -> str:
    """The 'Access over time' bar — proportional, tone-colored phases with
    labeled ends. Driven by the optional ``status.track`` segment list."""
    track = (status or {}).get("track") if isinstance(status, dict) else None
    if not isinstance(track, list) or not track:
        return ""
    segs, weights = [], []
    for s in track:
        w = max(float(s.get("weight") or 1), 0.0001)
        weights.append(w)
    total = sum(weights) or 1
    for s, w in zip(track, weights):
        tone = _sl_tone(s)
        segs.append(
            f'<span class="sl-track-seg tone-{tone}-bg" style="flex:0 0 {w / total * 100:.3f}%"></span>'
        )

    def _end(seg: dict, dot_left: bool) -> str:
        tone = _sl_tone(seg)
        label = squeeze(seg.get("label"))
        detail = squeeze(seg.get("detail"))
        text = label + (f" · {detail}" if detail else "")
        dot = "● " if dot_left else ""
        tail = "" if dot_left else " ●"
        return f'<span class="tone-{tone}-fg">{dot}{escape(text)}{tail}</span>'

    ends = f"{_end(track[0], True)}{_end(track[-1], False)}"
    legend = "".join(
        f'<li><span class="sl-track-key tone-{_sl_tone(seg)}-bg"></span>'
        f'<span>{escape(squeeze(seg.get("label")))}'
        f'{escape(" · " + squeeze(seg.get("detail"))) if squeeze(seg.get("detail")) else ""}</span></li>'
        for seg in track
    )
    return (
        '<p class="sl-rail-label">State over time</p>'
        f'<div class="sl-track">{"".join(segs)}</div>'
        f'<div class="sl-track-ends">{ends}</div>'
        f'<ul class="sl-track-legend">{"".join(legend)}</ul>'
    )


def _sl_beat_sources(items: list[dict]) -> int:
    """Distinct source count across a beat's items (for 'verified across N')."""
    srcs: set[str] = set()
    for it in items:
        if it.get("source"):
            srcs.add(str(it["source"]))
        for s in it.get("sources") or []:
            srcs.add(str(s))
    return len(srcs)


def _sl_item_time(item: dict) -> datetime:
    """Sortable publication time for Arc fallback placement."""
    published = iso_or_none(item.get("published"))
    return datetime.fromisoformat(published) if published else datetime.max.replace(tzinfo=timezone.utc)


def _sl_insert_uncovered(
    rendered: list[tuple[dict, list[dict]]], leftover: list[dict]
) -> list[tuple[dict, list[dict]]]:
    """Insert unassigned source items at their chronological position.

    Editorial beats should cover every displayed item, but the renderer remains
    lossless when a freshly reclustered item arrives before the editor refreshes
    the sidecar. It must not append an early article after the "Now" beat.
    """
    out = list(rendered)
    for item in sorted(leftover, key=_sl_item_time):
        item_time = _sl_item_time(item)
        insert_at = len(out)
        for i, (_, items) in enumerate(out):
            if items and item_time < min(_sl_item_time(it) for it in items):
                insert_at = i
                break
        fallback = {
            "kicker": "Context",
            "tone": "neutral",
            "headline": squeeze(item.get("title")) or "Additional context",
        }
        out.insert(insert_at, (fallback, [item]))
    return out


def _sl_arc_view(
    sl: dict, beats: list[dict], story_sids: set[str], prov: dict, status: dict
) -> str:
    """The narrative arc: an access track + a spine of editor-defined beats, each
    grouping the source items that moved the story. Items not placed in any beat
    are inserted as neutral context at their chronological position so nothing
    is dropped or shown after a later "Now" beat."""
    by_sid: dict[str, dict] = {}
    for day in sl.get("days") or []:
        for it in day.get("items") or []:
            if it.get("sid"):
                by_sid[str(it["sid"])] = it

    placed: set[str] = set()
    rendered: list[tuple[dict, list[dict]]] = []  # (beat, items)
    for beat in beats:
        items = [by_sid[s] for s in beat.get("sids") or [] if s in by_sid]
        if not items:
            continue
        placed.update(str(it["sid"]) for it in items)
        rendered.append((beat, items))
    leftover = [it for sid, it in by_sid.items() if sid not in placed]
    if leftover:
        rendered = _sl_insert_uncovered(rendered, leftover)
    if not rendered:
        return ""

    # Prefer the editor's access track; fall back to a one-segment-per-beat rail.
    track = _sl_access_track(status)
    if not track:
        segs = "".join(
            f'<span class="sl-rail-seg tone-{_sl_tone(b)}-bg"></span>' for b, _ in rendered
        )
        first_lbl = _sl_short_date((rendered[0][1] or [{}])[0].get("published"))
        last_lbl = _sl_short_date((rendered[-1][1] or [{}])[-1].get("published"))
        track = (
            '<p class="sl-rail-label">Arc</p>'
            f'<div class="sl-rail">{segs}</div>'
            f'<div class="sl-rail-ends"><span>{escape(first_lbl)}</span>'
            f"<span>{escape(last_lbl)} · now</span></div>"
        )

    blocks = []
    for idx, (beat, items) in enumerate(rendered):
        tone = _sl_tone(beat)
        when = _sl_date_range(items)
        kicker = squeeze(beat.get("kicker")) or "UPDATE"
        kicker_txt = f"{kicker.upper()}" + (f" · {when}" if when else "")
        summary = squeeze(beat.get("summary"))
        # If any item in the beat is editor-verified, surface a corroboration
        # line. The count is the editor's asserted source count (so it agrees
        # with the per-item badge), falling back to the beat's distinct sources.
        vcounts = []
        for it in items:
            v = (prov.get(str(it.get("sid"))) or {}).get("verified")
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                vcounts.append(int(v))
            elif v:
                vcounts.append(0)
        verified = bool(vcounts)
        n_sources = max(vcounts) if vcounts and max(vcounts) > 1 else _sl_beat_sources(items)
        check = (
            f' <span class="sl-ok">✓ corroborated across {n_sources} sources</span>'
            if verified
            else ""
        )
        # Only the turn beat shows a descriptive line by default (it carries the
        # corroboration note); the rest stay a clean headline + meta line.
        sum_html = (
            f'<div class="sl-beat-sum">{escape(summary)}{check}</div>'
            if ((summary and tone == "turn") or check)
            else ""
        )
        n = len(items)
        # Agent attribution as quiet text in the meta line (not pills): which
        # agent surfaced or re-statused this beat, from the provenance map.
        hints = []
        if any(
            str((prov.get(str(it.get("sid"))) or {}).get("surfaced_by") or "").lower() == "scout"
            for it in items
        ):
            hints.append("scout")
        if any((prov.get(str(it.get("sid"))) or {}).get("status_update") for it in items):
            hints.append("watcher updated status")
        meta = f'{n} source{"s" if n != 1 else ""}'
        if hints:
            meta += " · " + " · ".join(hints)
        show = f"show source{'s' if n != 1 else ''}"
        cards = "".join(
            _sl_item_card(it, story_sids, emphasize=(tone == "turn")) for it in items
        )
        # Beats are collapsed by default — the spine reads as a scannable arc;
        # click any beat to reveal its source cards.
        blocks.append(
            f'<details class="sl-beat tone-{tone}">'
            '<summary><span class="sl-node"></span>'
            f'<div class="sl-kicker">{escape(kicker_txt)}</div>'
            f'<div class="sl-beat-title">{escape(squeeze(beat.get("headline")) or "Update")}</div>'
            f'{sum_html}'
            f'<div class="sl-show">{escape(meta)} · <span class="sl-show-link">{escape(show)} <span class="ico ico-chevron-down" aria-hidden="true"></span></span></div>'
            f'</summary><div class="sl-cards">{cards}</div></details>'
        )
    return f'{track}<div class="sl-spine">{"".join(blocks)}</div>'


def _sl_tone(obj: dict) -> str:
    tone = str((obj or {}).get("tone") or "neutral").lower()
    return tone if tone in STORYLINE_TONES else "neutral"


def _sl_status_banner(status: dict, *, show_detail: bool = True) -> str:
    if not isinstance(status, dict):
        return ""
    state = squeeze(status.get("state"))
    detail = squeeze(status.get("detail"))
    if not state and not detail:
        return ""
    tone = _sl_tone(status)
    meta_bits = []
    changed = _sl_short_date(status.get("changed")) or squeeze(status.get("changed"))
    if changed:
        meta_bits.append(f"status changed {changed}")
    if squeeze(status.get("reenable")):
        meta_bits.append(squeeze(status.get("reenable")))
    meta = (
        f'<span class="sl-status-meta">{escape(" · ".join(meta_bits))}</span>'
        if meta_bits
        else ""
    )
    state_html = f'<span class="sl-state">{escape(state)}</span>' if state else ""
    detail_html = (
        f'<p class="sl-status-detail">{escape(detail)}</p>'
        if detail and show_detail
        else ""
    )
    return (
        f'<div class="sl-status tone-{tone}">'
        f'<div class="sl-status-head"><span class="sl-dot"></span>'
        f'<span class="sl-status-label">Current state</span>{state_html}{meta}</div>'
        f"{detail_html}</div>"
    )


def _sl_watch(open_questions: list, take: str) -> str:
    qs = [squeeze(q) for q in (open_questions or []) if squeeze(q)]
    take = squeeze(take)
    if not qs and not take:
        return ""
    inner = '<p class="sl-watch-label">What to watch — open questions</p>'
    if qs:
        lis = "".join(f"<li>{escape(q)}</li>" for q in qs)
        inner += f"<ul>{lis}</ul>"
    if take:
        inner += (
            f'<div class="sl-take"><span class="ico ico-lightbulb" aria-hidden="true"></span> <b>Take for builders:</b> {escape(take)}</div>'
        )
    return f'<div class="sl-watch">{inner}</div>'


def _sl_agents(sl: dict, beats: list[dict], prov: dict, status: dict) -> list[tuple[str, str, str]]:
    """The named agents that touched this thread, as (css, name, what) — each
    backed by a real signal so the strip never claims work that didn't happen:
    scout from ``via_scout``/provenance, editor from the narrative,
    corroboration from editor-verified items, watcher from status changes."""
    rows: list[tuple[str, str, str]] = []
    scout_n = sum(1 for p in prov.values() if str((p or {}).get("surfaced_by") or "").lower() == "scout")
    if sl.get("via_scout") or scout_n:
        what = f"surfaced {scout_n}" if scout_n else "surfaced this thread"
        rows.append(("a-scout", "scout", what))
    ed = sl.get("editorial") or {}
    if ed.get("tldr"):
        nb = len([b for b in beats if b.get("sids")])
        rows.append(("a-editor", "editor", f"wrote the arc · {nb} beats" if nb else "wrote TL;DR"))
    verified_n = sum(1 for p in prov.values() if (p or {}).get("verified"))
    if verified_n:
        rows.append(("a-check", "corroboration", f"{verified_n} source checks"))
    status_n = sum(1 for p in prov.values() if (p or {}).get("status_update"))
    if not status_n and isinstance(status, dict) and status.get("changed"):
        status_n = 1
    if status_n:
        rows.append(("a-watch", "watcher", f"{status_n} status change" + ("s" if status_n != 1 else "")))
    return rows


def _sl_agents_strip(agents: list[tuple[str, str, str]]) -> str:
    if not agents:
        return ""
    bits = [
        f'<span><b class="{css}">{escape(name)}</b> {escape(what)}</span>'
        for css, name, what in agents
    ]
    return (
        '<details class="sl-agents"><summary class="sl-watch-label">How this thread was built</summary>'
        f'<div class="sl-agent-row">{"".join(bits)}</div></details>'
    )


SL_FOOTER_NOTE = (
    "Storylines are threaded mechanically from the feed: stories that share a "
    "distinctive anchor across multiple days and sources. Each item links to "
    "its original source. The evidence trace, current state, and open questions are written by "
    "the editor routine and refreshed whenever a new beat lands."
)


def storyline_hero(sl: dict) -> str:
    """The bespoke storyline header: the story name as the hero H1 with an inline
    Follow button (passed to render_page as ``title_html``), so the page reads as
    a dedicated story rather than a generic recap with the name demoted."""
    label = squeeze(sl.get("label")) or str(sl.get("slug") or "")
    slug = str(sl.get("slug") or "")
    last_updated = str(sl.get("last_updated") or "")
    return (
        '<div class="sl-hero">'
        '<div class="sl-hero-copy">'
        '<p class="sl-hero-kicker">Operational story trace</p>'
        f'<h2 class="recap-title">{escape(label)}</h2>'
        '</div>'
        '<button id="followBtn" type="button" class="primary" '
        f'data-slug="{escape(slug)}" data-last-updated="{escape(last_updated)}" '
        'aria-pressed="false" aria-describedby="followHint">+ Follow this story</button>'
        '<p id="followHint" class="sl-follow-hint" aria-live="polite">'
        'Follow in this browser to see new updates on the Today page.</p>'
        # Follow-by-email slot, filled by web/subscribe-inline.js once the
        # reader follows (and only when in-page email signup is enabled).
        f'<div class="sl-follow-email" data-follow-email="{escape(slug)}" hidden></div>'
        "</div>"
    )


def render_storyline_body(sl: dict, story_sids: set[str]) -> str:
    parts = []
    ed = sl.get("editorial") or {}
    whats_new = squeeze(ed.get("whats_new"))
    status_html = _sl_status_banner(ed.get("status"), show_detail=not bool(whats_new))
    brief_parts = []
    if whats_new:
        brief_parts.append(
            '<section class="sl-latest" aria-labelledby="latestChangeLabel">'
            '<div class="sl-latest-head"><span class="sl-latest-dot"></span>'
            '<p id="latestChangeLabel" class="sl-watch-label">Latest change</p></div>'
            f"<p>{escape(whats_new)}</p></section>"
        )

    take = squeeze(ed.get("take_for_builders")) or squeeze(ed.get("why_it_matters"))
    if take:
        brief_parts.append(
            '<aside class="sl-builder-take">'
            '<p class="sl-builder-label">Builder action</p>'
            f'<p>{escape(take)}</p></aside>'
        )
    if status_html or brief_parts:
        brief = (
            f'<div class="sl-delta-grid">{"".join(brief_parts)}</div>'
            if brief_parts
            else ""
        )
        parts.append(f'<section class="sl-command">{status_html}{brief}</section>')

    tldr = squeeze(ed.get("tldr"))
    if tldr:
        parts.append(
            '<details class="sl-background"><summary>'
            '<span class="sl-background-label">Earlier context</span>'
            '<span class="sl-background-title">The story so far</span>'
            '</summary><div class="sl-background-body">'
            f"<p>{escape(tldr)}</p></div></details>"
        )

    status = ed.get("status") if isinstance(ed.get("status"), dict) else {}
    prov = ed.get("provenance") if isinstance(ed.get("provenance"), dict) else {}
    beats = [b for b in (ed.get("beats") or []) if isinstance(b, dict)]
    agents = _sl_agents(sl, beats, prov, status)
    arc_html = _sl_arc_view(sl, beats, story_sids, prov, status) if beats else ""
    timeline_html = _sl_timeline_view(sl, story_sids)

    if arc_html:
        note = "editor-curated · source-linked"
        parts.append(
            '<div class="sl-tabs" role="tablist" aria-label="Storyline views">'
            '<button id="arcTab" class="sl-tab is-active" type="button" role="tab" '
            'aria-controls="arcView" aria-selected="true" data-view="arc">Evidence trace</button>'
            '<button id="timelineTab" class="sl-tab" type="button" role="tab" '
            'aria-controls="timelineView" aria-selected="false" data-view="timeline">Source timeline</button>'
            f'<span class="sl-tab-note">{escape(note)}</span></div>'
        )
        parts.append(f'<div id="arcView" role="tabpanel" aria-labelledby="arcTab" data-sl-view="arc">{arc_html}</div>')
        parts.append(f'<div id="timelineView" role="tabpanel" aria-labelledby="timelineTab" data-sl-view="timeline" hidden>{timeline_html}</div>')
    else:
        parts.append(timeline_html)

    parts.append(_sl_watch(ed.get("open_questions"), ""))
    parts.append(_sl_agents_strip(agents))
    parts.append(
        subscribe_cta_html(
            "storyline_end",
            "Catch the next turn in the daily brief.",
            "The daily brief and weekly recap flag threads that moved, including this one.",
        )
    )
    parts.append(f'<p class="sl-note">{escape(SL_FOOTER_NOTE)}</p>')
    return "".join(p for p in parts if p)


# A superseded slug-fork (a detail file whose members are mostly contained in a
# *currently active* storyline) redirects to the live thread instead of serving a
# narrative-less duplicate. Detail files are never pruned (shared links must keep
# working), so the redirect is the no-delete way to honor an old permalink.
REDIRECT_MIN_OVERLAP = 0.6


def _detail_sids(sl: dict) -> set[str]:
    return {
        str(it.get("sid"))
        for day in sl.get("days") or []
        for it in day.get("items") or []
        if it.get("sid")
    }


def _redirect_target(sl: dict, active_members: dict[str, set[str]]) -> str | None:
    """The active slug a superseded fork should redirect to, or None.

    Redirects when the fork's members are >= REDIRECT_MIN_OVERLAP contained in an
    active storyline — so a genuinely distinct aged-out thread (low overlap) keeps
    its own page; only same-thread duplicates fold into the live slug.
    """
    sids = _detail_sids(sl)
    if not sids:
        return None
    best, best_overlap = None, 0.0
    for slug, members in active_members.items():
        if slug == sl.get("slug") or not members:
            continue
        overlap = len(sids & members) / len(sids)
        if overlap > best_overlap:
            best, best_overlap = slug, overlap
    return best if best_overlap >= REDIRECT_MIN_OVERLAP else None


def render_redirect_page(base_url: str, slug: str, target_slug: str) -> str:
    """Tiny noindex redirect document for a superseded storyline permalink."""
    target_path = f"/storyline/{target_slug}"
    canonical = f"{base_url}{target_path}"
    t = escape(target_path)
    return (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">"
        "<meta name=\"robots\" content=\"noindex, follow\">"
        f"<link rel=\"canonical\" href=\"{escape(canonical)}\">"
        f"<meta http-equiv=\"refresh\" content=\"0; url={t}\">"
        "<title>Storyline moved</title>"
        f"<script>location.replace({json.dumps(target_path)});</script>"
        "</head><body style=\"font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;padding:0 1rem\">"
        f"<p>This storyline has merged into <a href=\"{t}\">the current thread</a>.</p>"
        "</body></html>\n"
    )


def storyline_slugs_where(judged) -> set[str]:
    """Slugs whose narrative sidecar passes ``judged`` (``is_narrated``, ``is_rejected``)."""
    return {path.stem for path in (STORYLINES_DIR / "narratives").glob("*.json") if judged(load_json(path))}


def render_withdrawn_storyline_page(base_url: str, slug: str, lang: str) -> str:
    """The page at a rejected storyline's address: its links work, its stories are not shown as one."""
    ui = locales.ui(lang)
    title, body = ui["storyline.withdrawnTitle"], ui["storyline.withdrawnBody"]
    return render_page(
        title=title,
        description=body,
        canonical=f"{base_url}{locales.path(lang, f'/storyline/{slug}')}",
        published=None,
        h1=ui["nav.storylines"],
        meta_line="",
        json_href="",
        archive="",
        recap_title=title,
        recap_range="",
        intro_html="",
        body_html=(
            f"<p>{escape(body)}</p>"
            f'<p><a class="primary" href="/storylines">{escape(ui["storyline.withdrawnLink"])}</a></p>'
        ),
        robots="noindex,follow",
        lang=lang,
    )


def storyline_page_html(
    base_url: str,
    sl: dict,
    story_sids: set[str],
    i18n_pages: dict[str, list[dict]] | None = None,
    card: dict | None = None,
) -> str:
    """One storyline page. ``card`` is the storyline the share card is drawn
    from: the English one when ``sl`` carries translated text."""
    slug = str(sl.get("slug") or "")
    label = squeeze(sl.get("label")) or slug
    title = f"{label} — AI storyline"
    ed = sl.get("editorial") or {}
    description = clip(
        squeeze(ed.get("tldr")) or squeeze(sl.get("latest_title")) or label, 250
    )
    canonical = f"{base_url}/storyline/{slug}"
    source_path = f"/storyline/{slug}"
    first_seen = iso_or_none(sl.get("first_seen"))
    meta_bits = [
        f"{sl.get('item_count', 0)} items",
        f"{sl.get('source_count', 0)} sources",
        f"{sl.get('day_count', 0)} days",
    ]
    card = card or sl
    card_ed = card.get("editorial") or {}
    og_rel = og_cards.ensure(
        "storyline",
        slug,
        kicker="AI storyline · what happened next",
        title=squeeze(card.get("label")) or slug,
        stats=" · ".join(meta_bits),
        dateline=og_storyline_dateline(card),
        dek=clip(squeeze(card_ed.get("whats_new")) or squeeze(card.get("latest_title")), 200),
    )
    return render_page(
        title=title,
        description=description,
        canonical=canonical,
        published=first_seen,
        h1="AI Storyline",
        meta_line=" · ".join(meta_bits),
        json_href=f"/api/storylines?slug={slug}",
        archive="",
        recap_title=label,
        recap_range="",
        title_html=storyline_hero(sl),
        intro_html="",
        body_html=render_storyline_body(sl, story_sids),
        image=f"{base_url}{og_rel}" if og_rel else "",
        json_ld=[
            article_node(
                type_="NewsArticle",
                title=title,
                description=description,
                canonical=canonical,
                published=first_seen,
                base_url=base_url,
            ),
            breadcrumb_node(
                base_url,
                [("Home", "/"), ("Storylines", "/storylines"), (label, f"/storyline/{slug}")],
            ),
        ],
        extra_js=STORYLINE_FOLLOW_JS + STORYLINE_ARC_JS,
        extra_css=STORYLINE_ARC_CSS,
        alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
        language_links=language_links_for_path(source_path, i18n_pages),
    )


def render_storyline_pages(
    base_url: str,
    details: list[dict],
    active_slugs: set[str],
    story_sids: set[str],
    active_members: dict[str, set[str]] | None = None,
    i18n_pages: dict[str, list[dict]] | None = None,
    rejected_slugs: set[str] = frozenset(),
) -> list[tuple[str, str | None]]:
    """Render web/storyline/<slug>.html for every storyline timeline file.

    Active storylines (still in the index window) are returned for the sitemap;
    aged-out threads stay rendered so shared links keep working, just unlisted.
    A superseded slug-fork redirects to its live thread instead of serving a
    duplicate (see ``_redirect_target``), and a rejected one says that it was
    withdrawn.
    """
    active_members = active_members or {}
    out_dir = WEB_DIR / "storyline"
    sitemap_entries: list[tuple[str, str | None]] = []
    written: set[str] = set()
    for sl in details:
        slug = str(sl.get("slug") or "")
        if not SLUG_RE.match(slug):
            continue
        if slug not in active_slugs:
            target = _redirect_target(sl, active_members)
            if target:
                out_dir.mkdir(parents=True, exist_ok=True)
                stub = render_redirect_page(base_url, slug, target)
                (out_dir / f"{slug}.html").write_text(stub, encoding="utf-8")
                # A translation made before the merge must not keep serving a
                # localized copy of the stub as a canonical page.
                for localized in WEB_DIR.glob(f"*/storyline/{slug}.html"):
                    localized.write_text(stub, encoding="utf-8")
                written.add(f"{slug}.html")
                continue
            if slug in rejected_slugs:
                out_dir.mkdir(parents=True, exist_ok=True)
                for code in (locales.DEFAULT, *locales.others(locales.DEFAULT)):
                    page = WEB_DIR / locales.path(code, f"/storyline/{slug}.html").lstrip("/")
                    if code == locales.DEFAULT or page.is_file():
                        page.write_text(render_withdrawn_storyline_page(base_url, slug, code), encoding="utf-8")
                written.add(f"{slug}.html")
                continue
        first_seen = iso_or_none(sl.get("first_seen"))
        last_updated = iso_or_none(sl.get("last_updated"))
        html = storyline_page_html(base_url, sl, story_sids, i18n_pages)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{slug}.html").write_text(html, encoding="utf-8")
        written.add(f"{slug}.html")
        if slug in active_slugs:
            lastmod = (last_updated or first_seen or "")[:10] or None
            sitemap_entries.append((slug, lastmod))
    prune_orphans(out_dir, SLUG_HTML_RE, written)
    sitemap_entries.sort(key=lambda t: t[1] or "", reverse=True)
    return sitemap_entries


@functools.cache
def locale_topic_links(locale: str) -> topic_links.TopicLinks:
    return topic_links.load(ROOT / "data", WEB_DIR, locale)


def load_wiki() -> dict:
    """The compiled agent-engineering wiki (pipeline/build_wiki.py output)."""
    return load_json(WIKI_DIR / "index.json") or {}


KIND_BADGE = {"obstacle": "Obstacle", "solution": "Solution"}
KIND_LABEL = {"obstacle": "Obstacle", "solution": "Solution"}


# Shared "AI operations instrument" styling for the knowledge map (/map) and the
# topic nodes (/topic/<slug>). Reuses the daily/weekly token system + type, then
# adds two page-specific structural devices:
#   - /map  : an obstacle → solution adjacency map (a scannable bipartite graph,
#             grouped by area), not a grid of topic cards.
#   - /topic: a problem readout — status line, TL;DR lead, a graph-neighborhood
#             cross-link panel, the synthesized sections as a left-rail dossier,
#             and a source ledger. Semantic state, not a chronology.
WIKI_PAGE_CSS = """\
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    code {
      font-family: var(--font-code); font-size: 0.85em;
      padding: 0.12rem 0.3rem; background: var(--brief-wash, var(--card));
      border: 1px solid var(--border); border-radius: 4px; color: var(--fg); }
    #meta { font-family:var(--font-mono); font-size:.8125rem; letter-spacing:.03em; }
    menu a[role="button"], .menu-share, .archive select {
      font-family:var(--font-mono); font-size:.75rem; letter-spacing:.03em;
      padding:.42rem .6rem; min-height:34px; display:inline-flex; align-items:center;
      border:1px solid var(--border); border-radius: var(--radius-control); background:transparent; color:var(--fg);
      text-decoration:none; cursor:pointer; transition:border-color .12s ease, color .12s ease; }
    menu a[role="button"]:hover, .menu-share:hover, .archive select:hover {
      border-color:var(--accent); color:var(--accent); background:transparent; text-decoration:none; }
    .menu-share.copied { color:var(--muted); border-color:var(--border); }

    /* Shared hero. */
    .wiki-hero { margin:2.3rem 0 1.7rem; }
    .wiki-kicker { margin:0 0 .55rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--accent); }
    .wiki-headline { margin:0; max-width:30ch; font-family:var(--font-display);
      font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); font-size:var(--title-size); }
    .map .wiki-headline { font-size:var(--title-size); max-width:24ch; }
    .wiki-thesis { max-width:46rem; margin:1rem 0 0; font-size:1rem; line-height:calc(1.62 + var(--lead, 0)); }
    .wiki-readout { margin:1rem 0 0; font-family:var(--font-mono);
      font-size:.75rem; letter-spacing:.04em; color:var(--muted); }
    .wiki-readout .on { color:var(--signal); }
    .wiki-readout .sep { color:var(--separator); margin:0 .45rem; }

    /* ---- /map : obstacle → solution adjacency map ---- */
    .map-legend { margin:1.6rem 0 0; padding:1rem 0 0; border-top:1px solid var(--border); }
    .map-legend h3 { margin:0; font-size:1rem; font-weight:650; }
    .map-legend ul { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(100%, 17rem), 1fr));
      gap:0 1.75rem; margin:.4rem 0 0; padding:0; list-style:none; }
    .map-legend li { margin:0; }
    .map-legend a { display:block; padding:.4rem 0; font-weight:600; text-decoration:none; }
    .map-legend a:hover { text-decoration:underline; }

    .map-area { margin:2.4rem 0 0; scroll-margin-top:1rem; }
    .map-area-head { display:flex; align-items:baseline; gap:.7rem; padding:0 0 .2rem;
      border-bottom:2px solid var(--fg); }
    .map-area-head h2 { margin:0; font-family:var(--font-display);
      font-size:1.5rem; line-height:calc(1.2 + var(--lead, 0)); }
    .map-area-head .map-area-meta { font-family:var(--font-mono);
      font-size: .8125rem; letter-spacing: 0; text-transform: none; color:var(--muted); }
    .map-row { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:0;
      border:0; border-bottom:1px solid var(--border); border-radius:0; padding:0; background:transparent; }
    .map-obstacle { padding:1.1rem 1.6rem 1.2rem 0; border-right:1px solid var(--border); }
    .map-solutions { padding:1.1rem 0 1.2rem 1.6rem; }
    .map-tag { display:block; font-family:var(--font-mono); font-size: .8125rem;
      font-weight:700; letter-spacing: 0; text-transform: none; margin:0 0 .45rem; }
    .map-obstacle .map-tag { color:var(--warm); }
    .map-solutions .map-tag { color:var(--accent); }
    .map-obstacle h3 { margin:0 0 .35rem; font-family:var(--font-display);
      font-size:1.2rem; line-height:calc(1.25 + var(--lead, 0)); }
    .map-obstacle h3 a { color:inherit; text-decoration:none; }
    .map-obstacle h3 a:hover { color:var(--accent); }
    .map-summary { margin:0; font-size:.875rem; line-height:calc(1.55 + var(--lead, 0)); color:var(--muted); }
    .map-solutions ul { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.5rem; }
    .map-solutions li { position:relative; padding-left:1.3rem; font-size:.9375rem; line-height:calc(1.4 + var(--lead, 0)); }
    .map-solutions li::before { content:"→"; position:absolute; left:0; top:0; color:var(--accent); font-weight:700; }
    .map-solutions a { text-decoration:none; }
    .map-solutions a:hover { text-decoration:underline; }
    .map-none { color:var(--muted); font-size:.875rem; font-style:italic; }

    /* ---- /topic : problem readout ---- */
    .topic-lead { max-width:44rem; margin:.4rem 0 0; font-size:1.18rem; line-height:calc(1.55 + var(--lead, 0)); }
    .topic-lead p { margin:0; }
    .topic-xlinks { display:grid; grid-template-columns:repeat(auto-fit,minmax(15rem,1fr)); gap:1.4rem 2rem;
      margin:1.6rem 0 0; padding:1.1rem 1.2rem; border: 1px solid var(--border); background:var(--brief-wash); border-radius: 12px; }
    .topic-xgroup-label { display:block; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--label);
      margin:0 0 .6rem; }
    .topic-xlinks ul { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.5rem; }
    .topic-xlinks li { font-size:1rem; line-height:calc(1.4 + var(--lead, 0)); }
    .topic-xlinks a { text-decoration:none; font-weight:600; }
    .topic-xlinks a:hover { text-decoration:underline; }

    .topic-techniques { margin:1.8rem 0 0; scroll-margin-top:5rem; }
    .topic-technique { margin:0; padding:1.05rem 0 1.1rem; border:0; border-top:1px solid var(--border);
      border-radius:0; background:transparent; box-shadow:none; scroll-margin-top:5rem; max-width:46rem; }
    .topic-technique:target { background:var(--brief-wash); box-shadow:-.8rem 0 0 var(--brief-wash), .8rem 0 0 var(--brief-wash); }
    .topic-technique h3 { margin:0 0 .35rem; font-size:1.15rem; line-height:calc(1.35 + var(--lead, 0)); font-weight:650; }
    .topic-technique h3 a { color:inherit; text-decoration:none; }
    .topic-technique h3 a:hover { color:var(--accent); }
    .topic-technique p { margin:0 0 .6rem; line-height:calc(1.6 + var(--lead, 0)); }
    .topic-technique .technique-problem, .topic-technique .technique-result { font-size:.9375rem; color:var(--muted); }
    .technique-apply > span:first-child, .technique-result > span:first-child { display:block;
      font-family:var(--font-mono); font-size:.8125rem; font-weight:700; color:var(--label); }
    .topic-technique .entry-meta { margin:0; }

    .topic-section { display:grid; grid-template-columns:minmax(10rem,.32fr) minmax(0,1.68fr);
      gap:.4rem 2.2rem; padding:1.6rem 0; border-bottom:1px solid var(--border); }
    .topic-section:first-of-type { border-top:1px solid var(--border); margin-top:1.8rem; }
    .topic-rail { font-family:var(--font-mono); font-size: .8125rem; font-weight:700;
      letter-spacing: 0; text-transform: none; color:var(--label); line-height:calc(1.4 + var(--lead, 0)); }
    .topic-prose { min-width:0; max-width:44rem; }
    .topic-prose p { margin:0 0 .9rem; font-size:1rem; line-height:calc(1.65 + var(--lead, 0)); }
    .topic-prose p:last-child { margin-bottom:0; }
    .topic-prose strong { font-weight:650; }
    .topic-evidence .topic-rail { color:var(--muted); }
    .topic-evidence details > summary, .topic-more > summary { cursor:pointer;
      font-family:var(--font-mono); font-size:.75rem; letter-spacing:.04em;
      color:var(--accent); padding:.3rem 0; }
    .topic-evidence details[open] > summary { margin-bottom:.7rem; }

    /* Findings (topic) + Recently filed (map): a dated ledger. */
    .wiki-latest { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.5rem; }
    .wiki-latest li { display:grid; grid-template-columns:6.6rem minmax(0,1fr); gap:.8rem;
      font-size:1rem; line-height:calc(1.4 + var(--lead, 0)); }
    .wiki-latest time { font-family:var(--font-mono); font-size:.75rem;
      color:var(--muted); padding-top:.18rem; white-space:nowrap; }
    .wiki-latest a { text-decoration:none; font-weight:600; }
    .wiki-latest a:hover { text-decoration:underline; }
    .wiki-latest .latest-topic { display:block; font-family:var(--font-mono);
      font-size: .8125rem; letter-spacing: 0; text-transform: none; color:var(--warm); margin:0 0 .1rem; }

    /* The guide: numbered steps, each with Do / Saves / Risk. */
    .topic-guide { margin:.4rem 0 0; max-width:46rem; scroll-margin-top:5rem; }
    .guide-week { margin:0 0 1.3rem; padding:.95rem 1.2rem 1rem; border:1px solid var(--border); border-radius:12px; background:var(--brief-wash); }
    .guide-week h3 { margin:0 0 .45rem; font-size:1.05rem; font-weight:650; }
    .guide-week .guide-body ul { padding:0; list-style:none; }
    .guide-step { scroll-margin-top:5rem; padding:1.1rem 0 1.2rem; border-top:1px solid var(--border); }
    .guide-step h3 { margin:0 0 .5rem; font-size:1.2rem; line-height:calc(1.35 + var(--lead, 0)); font-weight:650; }
    .guide-n { color:var(--accent); font-variant-numeric:tabular-nums; margin-right:.3rem; }
    .guide-body p, .guide-body ul { margin:0 0 .65rem; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .guide-body ul { padding-left:1.2rem; }
    .guide-body > :last-child { margin-bottom:0; }

    /* The pattern catalog: each pattern drawn as steps, side-by-side agents stacked. */
    .topic-patterns { margin-top:2.2rem; }
    .pattern-nav { margin:1.2rem 0 0; padding:.95rem 1.2rem 1rem; list-style:none; border:1px solid var(--border);
      border-radius:12px; background:var(--brief-wash); display:grid; gap:.7rem; }
    .pattern-nav li { font-size:.9375rem; line-height:calc(1.6 + var(--lead, 0)); }
    .pattern-nav span { display:block; font-weight:650; }
    .pattern-nav a { display:inline-block; margin-right:.9rem; }
    .pattern-group { margin-top:2.2rem; }
    .pattern-group > h3 { margin:0 0 .35rem; font-size:1.4rem; font-weight:650; line-height:calc(1.25 + var(--lead, 0)); }
    .pattern-group > p { margin:0 0 1rem; color:var(--muted); line-height:calc(1.6 + var(--lead, 0)); }
    .pattern { scroll-margin-top:5rem; padding:1.1rem 0 1.2rem; border-top:1px solid var(--border); }
    .pattern h4 { margin:0 0 .7rem; font-size:1.15rem; font-weight:650; line-height:calc(1.35 + var(--lead, 0)); }
    .flow { margin:0 0 .8rem; padding:0; list-style:none; display:flex; flex-wrap:wrap; align-items:center; gap:.5rem 0; }
    .flow-step { display:flex; flex-direction:column; gap:.3rem; position:relative; }
    .flow-step + .flow-step { margin-left:1.7rem; }
    .flow-step + .flow-step::before { content:"→"; position:absolute; left:-1.35rem; top:50%; transform:translateY(-50%); color:var(--muted); }
    .flow-step span { padding:.25rem .6rem; border:1px solid var(--border); border-radius:8px; background:var(--brief-wash);
      font-size:.875rem; line-height:calc(1.4 + var(--lead, 0)); text-align:center; }
    .pattern-sources { margin:.7rem 0 0; font-size:.875rem; line-height:calc(1.5 + var(--lead, 0)); color:var(--muted); }
    .flow-repeat { margin:-.3rem 0 .8rem; font-size:.875rem; color:var(--muted); }

    /* Findings: the newest by title, then every entry grouped by theme. */
    .topic-findings { margin:2.6rem 0 0; }
    .topic-findings > .wiki-latest a { font-weight:450; }
    .topic-developments { scroll-margin-top:5rem; }
    .topic-dev-title { margin:0 0 .7rem; font-family:var(--font-display);
      font-size:1.7rem; letter-spacing:calc(-.03em * var(--tight, 1)); line-height:calc(1.05 + var(--lead, 0)); }
    .topic-dev-title span { font-family:var(--font-mono); font-size:.8125rem;
      color:var(--muted); letter-spacing:0; margin-left:.3rem; vertical-align:middle; }
    .topic-theme-nav ul { margin:0; padding:0 0 1rem; list-style:none; display:flex; flex-wrap:wrap; gap:.45rem; }
    .topic-theme-nav a { display:inline-flex; align-items:center; gap:.45rem; padding:.36rem .6rem;
      border:1px solid var(--border); font-size:.875rem; text-decoration:none; color:var(--fg); }
    .topic-theme-nav a:hover { border-color:var(--accent); color:var(--accent); }
    .topic-theme-nav .count { font-family:var(--font-mono); font-size:.75rem; color:var(--muted); }
    .topic-theme { margin:1.4rem 0 0; scroll-margin-top:5rem; }
    .topic-theme-head { padding:0 0 .5rem; border-bottom:2px solid var(--fg); }
    .topic-theme-head h3 { margin:0; font-family:var(--font-display);
      font-size:1.3rem; line-height:calc(1.25 + var(--lead, 0)); }
    .topic-theme-meta { display:block; margin:.2rem 0 0; font-family:var(--font-mono);
      font-size: .8125rem; letter-spacing: 0; text-transform: none; color:var(--muted); }
    .topic-theme-head p { margin:.45rem 0 0; max-width:44rem; font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); color:var(--muted); }
    .wiki-entry { margin:0; padding:1.05rem 0 1.1rem; border:0; border-bottom:1px solid var(--border);
      border-radius: var(--radius-control); background:transparent; box-shadow:none; scroll-margin-top:5rem; max-width:46rem; }
    .wiki-entry:target { background:var(--brief-wash); box-shadow:-.8rem 0 0 var(--brief-wash), .8rem 0 0 var(--brief-wash); }
    .entry-meta { margin:0 0 .25rem; font-family:var(--font-mono); font-size:.75rem;
      color:var(--muted); letter-spacing:.03em; }
    .entry-meta .sep { color:var(--separator); margin:0 .4rem; }
    .entry-title { margin:0 0 .45rem; font-size:1.05rem; line-height:calc(1.35 + var(--lead, 0)); font-weight:650; }
    .entry-title a { color:inherit; text-decoration:none; }
    .entry-title a:hover { color:var(--accent); }
    .entry-body p { margin:0 0 .6rem; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .entry-body ul { margin:0 0 .6rem; padding-left:1.2rem; font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); }
    .entry-body > :last-child { margin-bottom:0; }
    .entry-sources { margin:.55rem 0 0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.25rem; }
    .entry-sources li { position:relative; padding-left:1.1rem; font-size:.875rem; line-height:calc(1.4 + var(--lead, 0)); }
    .entry-sources li::before { content:"↗"; position:absolute; left:0; top:0; color:var(--muted); }
    .entry-sources a { text-decoration:none; color:var(--muted); }
    .entry-sources a:hover { color:var(--accent); text-decoration:underline; }
    .entry-also { margin:.45rem 0 0; font-size:.8125rem; color:var(--muted); }
    .topic-more, .topic-evidence details { margin:.2rem 0 0; padding:0; border:0; border-radius: var(--radius-control);
      background:transparent; }
    .topic-more > summary { padding:.8rem 0; }
    @media (pointer: coarse) { .topic-more > summary, .topic-evidence details > summary { border-block:7px solid transparent; margin-block:-7px; background-clip:padding-box; } }

    /* /map additions */
    .map-row-meta { margin:.45rem 0 0; font-family:var(--font-mono);
      font-size:.75rem; letter-spacing:.04em; color:var(--muted); }
    .map-recent { margin:2rem 0 0; padding:1.1rem 1.2rem; border: 1px solid var(--border);
      background:var(--brief-wash); border-radius: 12px; }
    .map-recent h2 { margin:0; font-family:var(--font-display);
      font-size:1.35rem; line-height:calc(1.25 + var(--lead, 0)); }
    .map-recent-lede { margin:.3rem 0 .9rem; font-size:.875rem; color:var(--muted); }
    .evidence-list { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.55rem; }
    .evidence-list li { font-size:.9375rem; line-height:calc(1.45 + var(--lead, 0)); }
    .evidence-list .ev-story a { font-weight:600; text-decoration:none; }
    .evidence-list a { text-decoration:none; }
    .evidence-list a:hover { text-decoration:underline; }
    .evidence-list .ev-kind { font-family:var(--font-mono); font-size:.75rem;
      color:var(--muted); margin-left:.4rem; }

    button:focus-visible, a:focus-visible, select:focus-visible {
      outline:3px solid color-mix(in srgb,var(--accent) 50%,transparent); outline-offset:3px; }

    @media (max-width:620px) {
      main { padding-left:1rem; padding-right:1rem; }
      .map-row { grid-template-columns:1fr; }
      .map-obstacle { border-right:0; border-bottom:1px solid var(--border);
        padding:1.1rem 0 1rem; }
      .map-solutions { padding:1rem 0 1.2rem; }
      .topic-section { grid-template-columns:1fr; gap:.5rem; }
      .wiki-latest li { grid-template-columns:1fr; gap:.1rem; }
      .map-recent { padding:1rem .9rem; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
"""


def _slugify_area(area: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(area or "").lower()).strip("-") or "area"


def wiki_short_date(value) -> str:
    """'2026-10-05' -> 'Oct 5, 2026' (falls back to the raw string)."""
    raw = str(value or "")[:10]
    try:
        d = datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        return raw
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def wiki_topic_hero(node: dict) -> str:
    """Status readout + title for a /topic node (passed as title_html)."""
    kind = node.get("kind", "")
    bits = [f'<span class="on">{escape(KIND_BADGE.get(kind, kind))}</span>']
    if node.get("area"):
        area = str(node["area"])
        bits.append(f'<a href="/map#area-{escape(_slugify_area(area))}">{escape(AREA_LABELS.get(area, area))}</a>')
    if node.get("status"):
        bits.append(escape(str(node["status"])))
    n_entries = int(node.get("entry_count") or len(node.get("entries") or []))
    if n_entries:
        bits.append(f"{n_entries} entr{'y' if n_entries == 1 else 'ies'}")
    ev = node.get("evidence") or []
    if ev:
        bits.append(f"{len(ev)} source{'' if len(ev) == 1 else 's'}")
    updated = (iso_or_none(node.get("updated")) or str(node.get("updated") or ""))[:10]
    if updated:
        bits.append(f"updated {escape(updated)}")
    readout = '<span class="sep">·</span>'.join(bits)
    title = squeeze(node.get("title")) or node.get("slug", "")
    return (
        '<section class="wiki-hero">'
        '<p class="wiki-kicker"><a href="/map">Agent Know-How</a></p>'
        f'<h1 class="wiki-headline">{escape(title)}</h1>'
        f'<p class="wiki-readout">{readout}</p>'
        "</section>"
    )


# Entries shown per theme before the rest collapse behind "Show N earlier".
WIKI_THEME_VISIBLE = 3
# Playbook techniques a topic page shows before the rest collapse.
TOPIC_TECHNIQUES_VISIBLE = 3
# Entries a topic page lists by title before the folded rest.
WIKI_LATEST_ON_TOPIC = 5
# Entries in /map's cross-wiki "Recently filed" list.
WIKI_LATEST_ON_MAP = 10

# Opens the collapsed theme group that holds a #entry anchor, so links from
# "Findings" (and shared deep links) land on a visible entry.
WIKI_ENTRY_ANCHOR_JS = """<script>
(function () {
  function reveal() {
    var id = decodeURIComponent((location.hash || '').slice(1));
    if (!id) return;
    var el = document.getElementById(id);
    if (!el) return;
    for (var d = el.closest('details'); d; d = d.parentElement && d.parentElement.closest('details')) d.open = true;
    el.scrollIntoView();
  }
  window.addEventListener('hashchange', reveal);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', reveal);
  else reveal();
})();
</script>"""


def wiki_entry_html(entry: dict, nodes: dict) -> str:
    """One dated, source-backed entry card (anchor = entry id)."""
    eid = escape(str(entry.get("id") or ""))
    sources = entry.get("evidence") or []
    n = len(sources)
    meta = (
        f'<time datetime="{escape(str(entry.get("date") or ""))}">'
        f'{escape(wiki_short_date(entry.get("date")))}</time>'
        f'<span class="sep">·</span>{n} source{"" if n == 1 else "s"}'
    )
    src_items = "".join(
        f'<li><a href="/story/{escape(ev["sid"])}">{escape(squeeze(ev.get("title")) or ev["sid"])}</a></li>'
        for ev in sources
        if ev.get("sid")
    )
    also = [a for a in (entry.get("also") or []) if a.get("slug") in nodes]
    also_html = ""
    if also:
        links = ", ".join(
            f'<a href="/topic/{escape(a["slug"])}">{escape(squeeze(a.get("title")) or a["slug"])}</a>'
            for a in also
        )
        also_html = f'<p class="entry-also">Also relevant to {links}</p>'
    return (
        f'<article class="wiki-entry" id="{eid}">'
        f'<p class="entry-meta">{meta}</p>'
        f'<h4 class="entry-title"><a href="#{eid}">{escape(squeeze(entry.get("title")))}</a></h4>'
        f'<div class="entry-body">{entry.get("html") or ""}</div>'
        + (f'<ul class="entry-sources">{src_items}</ul>' if src_items else "")
        + also_html
        + "</article>"
    )


def topic_guide_html(node: dict) -> str:
    """The ordered plan of a topic page (``## What to do`` in its source)."""
    steps = []
    if node["guide"].get("week"):
        steps.append(f'<section class="guide-week"><h3>This week</h3><div class="guide-body">{node["guide"]["week"]["html"]}</div></section>')
    for step in node["guide"]["steps"]:
        number = f'<span class="guide-n">{step["n"]}</span> ' if step.get("n") else ""
        anchor = f' id="step-{step["n"]}"' if step.get("n") else ""
        steps.append(
            f'<section class="guide-step"{anchor}><h3>{number}{escape(squeeze(step["title"]))}</h3>'
            f'<div class="guide-body">{step["html"]}</div></section>'
        )
    return (
        f'<section class="topic-guide" id="what-to-do"{lang_attr(node["guide"].get("lang"))}>'
        f'<h2 class="topic-dev-title">{escape(squeeze(node.get("question")))}</h2>' + "".join(steps) + "</section>"
    )


def topic_patterns_html(node: dict) -> str:
    """The pattern catalog of a topic page (``## Patterns`` in its source)."""
    patterns = node["patterns"]

    def drawing(item: dict) -> str:
        steps = "".join(
            '<li class="flow-step">' + "".join(f"<span>{escape(squeeze(name))}</span>" for name in step["agents"]) + "</li>"
            for step in item["flow"]
        )
        repeat = f'<p class="flow-repeat">↺ {escape(squeeze(item["repeat"]))}</p>' if item.get("repeat") else ""
        return f'<ol class="flow">{steps}</ol>{repeat}'

    nav = "".join(
        f'<li><span>{escape(squeeze(group["title"]))}</span> '
        + " ".join(f'<a href="#{escape(item["id"])}">{escape(squeeze(item["title"]))}</a>' for item in group["items"])
        + "</li>"
        for group in patterns["groups"]
    )
    groups = "".join(
        f'<section class="pattern-group"><h3>{escape(squeeze(group["title"]))}</h3>{group["html"]}'
        + "".join(
            f'<section class="pattern" id="{escape(item["id"])}"><h4>{escape(squeeze(item["title"]))}</h4>'
            f'{drawing(item)}<div class="guide-body">{item["html"]}</div>'
            f'<p class="pattern-sources">Sources: {escape(", ".join(item["sites"]))} · last checked '
            f'<time datetime="{escape(item["checked"])}">{escape(wiki_short_date(item["checked"]))}</time></p></section>'
            for item in group["items"]
        )
        + "</section>"
        for group in patterns["groups"]
    )
    return (
        f'<section class="topic-guide topic-patterns" id="patterns"{lang_attr(patterns.get("lang"))}>'
        f'<h2 class="topic-dev-title">{escape(squeeze(node.get("question")) or "Patterns")}</h2>'
        f'<div class="guide-body">{patterns["html"]}</div><ul class="pattern-nav">{nav}</ul>{groups}</section>'
    )


def topic_link_items(links: Sequence[topic_links.Link]) -> str:
    return "".join(
        f'<li><a href="{escape(link.href)}"{lang_attr(link.lang)}>{escape(squeeze(link.title))}</a></li>'
        for link in links
    )


def lang_attr(lang: str | None) -> str:
    return f' lang="{escape(lang)}"' if lang else ""


def topic_technique_html(card: topic_links.Technique) -> str:
    """One Playbook card on its topic page (anchor = card id)."""
    cid = escape(card.id)
    lang = lang_attr(card.lang)
    meta = [EVIDENCE_LABELS.get(card.evidence, "")]
    if card.effort:
        meta.append(f"{card.effort} effort")
    source = (
        f'<a href="{escape(card.source_url)}" target="_blank" rel="noopener" data-track="topic-technique-source">'
        f"{escape(source_label({'source': card.source}, card.source_url))} →</a>"
        if card.source_url
        else ""
    )
    edition = f'<a href="/playbook/{escape(card.day)}">Playbook, {escape(wiki_short_date(card.day))}</a>'
    return (
        f'<article class="topic-technique" id="{cid}">'
        f'<h3><a href="#{cid}"{lang}>{escape(card.text["title"])}</a></h3>'
        f'<p class="technique-problem"{lang}>{escape(card.text["problem"])}</p>'
        f'<p class="technique-apply"><span>Apply</span><span{lang}>{escape(card.text["apply"])}</span></p>'
        f'<p class="technique-result"><span>Expected</span><span{lang}>{escape(card.text["result"])}</span></p>'
        f'<p class="entry-meta">{" · ".join(bit for bit in (*map(escape, filter(None, meta)), source, edition) if bit)}</p>'
        "</article>"
    )


def topic_techniques_html(cards: list[topic_links.Technique], *, folded: bool = False) -> str:
    """The Playbook cards of a topic: three and a fold, or all behind one line."""
    if folded:
        return (
            '<details class="topic-more topic-techniques" id="techniques">'
            f'<summary>Browse {"the technique" if len(cards) == 1 else f"all {len(cards)} techniques"} from the Playbook</summary>'
            + "".join(topic_technique_html(c) for c in cards)
            + "</details>"
        )
    shown, rest = cards[:TOPIC_TECHNIQUES_VISIBLE], cards[TOPIC_TECHNIQUES_VISIBLE:]
    more = ""
    if rest:
        more = (
            f'<details class="topic-more"><summary>Show {len(rest)} more technique{"" if len(rest) == 1 else "s"}</summary>'
            + "".join(topic_technique_html(c) for c in rest)
            + "</details>"
        )
    return (
        '<section class="topic-techniques" id="techniques">'
        f'<h2 class="topic-dev-title">What to try <span>{len(cards)}</span></h2>'
        + "".join(topic_technique_html(c) for c in shown)
        + more
        + "</section>"
    )


def wiki_latest_list(rows: list[dict], *, with_topic: bool) -> str:
    """Compact dated list of entries -> /topic/<slug>#<id>."""
    items = []
    for e in rows:
        href = f'/topic/{escape(str(e.get("topic") or ""))}#{escape(str(e.get("id") or ""))}'
        topic = (
            f'<span class="latest-topic">{escape(squeeze(e.get("topic_title")) or str(e.get("topic") or ""))}</span>'
            if with_topic
            else ""
        )
        items.append(
            f'<li><time datetime="{escape(str(e.get("date") or ""))}">'
            f'{escape(wiki_short_date(e.get("date")))}</time>'
            f'<span class="latest-main">{topic}<a href="{href}">{escape(squeeze(e.get("title")))}</a></span></li>'
        )
    return f'<ol class="wiki-latest">{"".join(items)}</ol>'


def render_topic_body(node: dict, nodes: dict, links: topic_links.TopicLinks = topic_links.TopicLinks()) -> str:
    """Body for a single /topic/<slug> node: the guide (or, without one, the
    TL;DR), the pattern catalog, the Playbook techniques, the findings, graph cross-links and
    Foundations concepts, the bounded overview, and a collapsed source ledger."""
    parts: list[str] = []
    guide = node.get("guide") or {}
    if guide:
        parts.append(topic_guide_html(node))

    # Without a guide the TL;DR is the lead; the rest become dossier sections.
    sections = node.get("sections") or []
    lead_html = ""
    body_sections = []
    for sec in sections:
        heading = squeeze(sec.get("heading"))
        html = sec.get("html") or ""
        if not html:
            continue
        is_summary = not lead_html and heading.lower().rstrip(":").replace(";", "").startswith("tl")
        if is_summary and not guide:
            lead_html = html
        elif is_summary:
            body_sections.append(("The problem", html))
        else:
            body_sections.append((heading, html))
    if lead_html:
        parts.append(f'<div class="topic-lead">{lead_html}</div>')
    if node.get("patterns"):
        parts.append(topic_patterns_html(node))

    techniques = links.techniques.get(str(node.get("slug")), [])
    if techniques:
        # A guide already links to the cards it uses; the rest must not compete with its order.
        parts.append(topic_techniques_html(techniques, folded=bool(guide or node.get("patterns"))))

    entries = [e for e in (node.get("entries") or []) if e.get("id")]
    themes = [t for t in (node.get("themes") or []) if t.get("key")]

    # Findings: the newest entries by title, then every entry by theme, folded.
    if entries:
        known = {t["key"] for t in themes}
        groups = [(t, [e for e in entries if e.get("theme") == t["key"]]) for t in themes]
        stray = [e for e in entries if e.get("theme") not in known]
        if stray:
            groups.append(({"key": "other", "title": "Other developments", "summary": ""}, stray))
        groups = [(t, es) for t, es in groups if es]
        nav = "".join(
            f'<li><a href="#theme-{escape(t["key"])}">{escape(squeeze(t.get("title")) or t["key"])}'
            f'<span class="count">{len(es)}</span></a></li>'
            for t, es in groups
        )
        blocks = []
        for t, es in groups:
            shown = "".join(wiki_entry_html(e, nodes) for e in es[:WIKI_THEME_VISIBLE])
            rest = es[WIKI_THEME_VISIBLE:]
            more = ""
            if rest:
                more = (
                    '<details class="topic-more">'
                    f"<summary>Show {len(rest)} earlier entr{'y' if len(rest) == 1 else 'ies'}</summary>"
                    + "".join(wiki_entry_html(e, nodes) for e in rest)
                    + "</details>"
                )
            summary = squeeze(t.get("summary"))
            blocks.append(
                f'<section class="topic-theme" id="theme-{escape(t["key"])}">'
                '<header class="topic-theme-head">'
                f'<h3>{escape(squeeze(t.get("title")) or t["key"])}</h3>'
                f'<span class="topic-theme-meta">{len(es)} entr{"y" if len(es) == 1 else "ies"}'
                f' · latest {escape(wiki_short_date(es[0].get("date")))}</span>'
                + (f"<p>{escape(summary)}</p>" if summary else "")
                + "</header>"
                f"{shown}{more}</section>"
            )
        latest = [dict(e, topic=node.get("slug")) for e in entries[:WIKI_LATEST_ON_TOPIC]]
        parts.append(
            '<section class="topic-findings">'
            f'<h2 class="topic-dev-title">Findings <span>{len(entries)}</span></h2>'
            f"{wiki_latest_list(latest, with_topic=False)}"
            '<details class="topic-more topic-developments" id="developments">'
            f'<summary>Read {"it" if len(entries) == 1 else f"all {len(entries)}"} in full, by theme</summary>'
            f'<nav class="topic-theme-nav" aria-label="Themes"><ul>{nav}</ul></nav>'
            + "".join(blocks)
            + "</details></section>"
        )

    # Graph neighborhood: obstacle -> solutions, solution -> obstacles, plus
    # related storylines. This is the reader's next hop across the graph.
    if node.get("kind") == "obstacle":
        linked, link_label = node.get("solutions") or [], "→ Solved by"
    else:
        linked, link_label = node.get("obstacles") or [], "→ Addresses"
    linked = [l for l in linked if l.get("slug") in nodes]
    storylines = node.get("related_storylines") or []
    concepts = links.concepts.get(str(node.get("slug")), [])
    xgroups = []
    if concepts:
        xgroups.append(
            '<div class="topic-xgroup topic-concepts"><span class="topic-xgroup-label">Understand why</span>'
            f"<ul>{topic_link_items(concepts)}</ul></div>"
        )
    if linked:
        lis = "".join(
            f'<li><a href="/topic/{escape(l["slug"])}">{escape(squeeze(l["title"]))}</a></li>'
            for l in linked
        )
        xgroups.append(
            f'<div class="topic-xgroup"><span class="topic-xgroup-label">{escape(link_label)}</span>'
            f"<ul>{lis}</ul></div>"
        )
    if storylines:
        lis = "".join(
            f'<li><a href="/storyline/{escape(sl["slug"])}"><span class="ico ico-trending-up" aria-hidden="true"></span> {escape(squeeze(sl["label"]))}</a></li>'
            for sl in storylines
        )
        xgroups.append(
            '<div class="topic-xgroup"><span class="topic-xgroup-label">Tracked in storylines</span>'
            f"<ul>{lis}</ul></div>"
        )
    if xgroups:
        parts.append(f'<aside class="topic-xlinks">{"".join(xgroups)}</aside>')

    # Synthesized state, as a left-rail dossier (label left, prose right).
    for heading, html in body_sections:
        parts.append(
            '<section class="topic-section">'
            f'<div class="topic-rail">{escape(heading)}</div>'
            f'<div class="topic-prose">{html}</div>'
            "</section>"
        )

    # Entries filed under neighbouring topics that list this one in `also`.
    cross = [e for e in (node.get("cross_entries") or []) if e.get("topic") in nodes]
    if cross:
        parts.append(
            '<section class="topic-section topic-cross">'
            '<div class="topic-rail">From related topics</div>'
            f'<div class="topic-prose">{wiki_latest_list(cross[:12], with_topic=True)}</div>'
            "</section>"
        )

    # Source ledger: every evidence sid resolves to a durable /story permalink.
    evidence = node.get("evidence") or []
    if evidence:
        items = "".join(
            f'<li class="ev-story"><a href="/story/{escape(ev["sid"])}">{escape(squeeze(ev["title"]))}</a></li>'
            for ev in evidence
        )
        label = f'Evidence · {len(evidence)} source{"" if len(evidence) == 1 else "s"}'
        ledger = f'<ul class="evidence-list">{items}</ul>'
        if entries:  # the entries already show their sources inline
            ledger = f"<details><summary>All sources behind this page</summary>{ledger}</details>"
        parts.append(
            '<section class="topic-section topic-evidence">'
            f'<div class="topic-rail">{label}</div>'
            f'<div class="topic-prose">{ledger}</div>'
            "</section>"
        )

    if entries or techniques:
        parts.append(WIKI_ENTRY_ANCHOR_JS)
    return f'<div class="topic">{chr(10).join(parts)}</div>'


# Words of a topic slug that are written in capitals.
SLUG_ACRONYMS = frozenset({"ai", "api", "kb", "llm", "mcp", "rag", "roi"})


def topic_search_title(node: dict) -> str:
    """A topic page's <title>: its question, else a title that opens with the
    term people search for. A solution's own title does. An obstacle's is a
    sentence ("Untrusted input and tools can hijack an agent"), so the term
    comes from its slug: "Prompt injection: Untrusted input ..."."""
    title = squeeze(node.get("title")) or str(node.get("slug") or "")
    if squeeze(node.get("question")):
        return squeeze(node["question"])
    if node.get("kind") != "obstacle":
        return title
    term = " ".join(w.upper() if w in SLUG_ACRONYMS else w for w in str(node["slug"]).split("-"))
    return title if term.casefold() in title.casefold() else f"{term[0].upper()}{term[1:]}: {title}"


def topic_page_html(
    base_url: str,
    slug: str,
    node: dict,
    nodes: dict,
    links: topic_links.TopicLinks,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> str:
    title = squeeze(node.get("title")) or slug
    description = clip(squeeze(node.get("summary")) or title, 250)
    canonical = f"{base_url}/topic/{slug}"
    source_path = f"/topic/{slug}"
    modified = iso_or_none(node.get("updated"))
    published = iso_or_none(min((str(e["date"]) for e in node.get("entries") or [] if e.get("date")), default=None))
    english = nodes.get(slug) or node
    area = str(english.get("area") or "")
    og_rel = og_cards.ensure(
        "topic",
        slug,
        kicker="Agent Know-How" + (f" · {AREA_LABELS.get(area, area)}" if area else ""),
        title=squeeze(english.get("question")) or squeeze(english.get("title")) or slug,
        # No counts or dates: they change with every entry, and each change
        # would commit a new image.
        stats="Techniques, findings and their sources",
        dek=clip(squeeze(english.get("summary")), 200),
    )
    image = f"{base_url}{og_rel}" if og_rel else ""
    return render_page(
        title=topic_search_title({"slug": slug, **node}),
        description=description,
        canonical=canonical,
        published=published,
        image=image,
        h1="",
        meta_line="",
        json_href="",
        archive="",
        recap_title=title,
        recap_range="",
        title_html=wiki_topic_hero(node),
        intro_html="",
        body_html=render_topic_body(node, nodes, links),
        extra_css=WIKI_PAGE_CSS,
        json_ld=[
            article_node(
                type_="Article",
                title=title,
                description=description,
                canonical=canonical,
                published=published,
                modified=modified,
                base_url=base_url,
                image=image,
            ),
            breadcrumb_node(
                base_url,
                [("Home", "/"), ("Agent Know-How", "/map"), (title, f"/topic/{slug}")],
            ),
        ],
        alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
        language_links=language_links_for_path(source_path, i18n_pages),
    )


def render_topic_pages(
    base_url: str,
    wiki: dict,
    links: topic_links.TopicLinks,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[tuple[str, str | None]]:
    """Render web/topic/<slug>.html for every wiki node; return sitemap entries."""
    nodes = wiki.get("nodes") or {}
    out_dir = WEB_DIR / "topic"
    sitemap_entries: list[tuple[str, str | None]] = []
    written: set[str] = set()
    for slug, node in nodes.items():
        if not SLUG_RE.match(slug):
            continue
        updated = iso_or_none(node.get("updated")) or node.get("updated") or None
        html = topic_page_html(base_url, slug, node, nodes, links, i18n_pages)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{slug}.html").write_text(html, encoding="utf-8")
        written.add(f"{slug}.html")
        lastmod = (updated or "")[:10] or None
        sitemap_entries.append((slug, lastmod))
    prune_orphans(out_dir, SLUG_HTML_RE, written)
    sitemap_entries.sort(key=lambda t: t[0])
    return sitemap_entries


def wiki_map_row_meta(node: dict, links: topic_links.TopicLinks) -> str:
    """'12 entries · 4 techniques · 2 concepts · updated Oct 5, 2026' under a topic on /map."""
    n = int(node.get("entry_count") or 0)
    techniques = len(links.techniques.get(node["slug"], []))
    concepts = len(links.concepts.get(node["slug"], []))
    bits = []
    if n:
        bits.append(f"{n} entr{'y' if n == 1 else 'ies'}")
    if techniques:
        bits.append(f"{techniques} technique{'' if techniques == 1 else 's'}")
    if concepts:
        bits.append(f"{concepts} concept{'' if concepts == 1 else 's'}")
    if node.get("updated"):
        bits.append(f"updated {escape(wiki_short_date(node.get('updated')))}")
    return f'<p class="map-row-meta">{" · ".join(bits)}</p>' if bits else ""


def wiki_map_body(wiki: dict, links: topic_links.TopicLinks = topic_links.TopicLinks()) -> str | None:
    """Build the /map body: the problems, each with its topics, obstacles before
    solutions, each beside the topics it links to (the edges); then the newest
    entries. None if no nodes."""
    nodes = wiki.get("nodes") or {}
    areas = wiki.get("areas") or []
    if not nodes:
        return None

    def row(node: dict) -> str:
        slug = node["slug"]
        if node.get("kind") == "obstacle":
            edges, edge_label = node.get("solutions"), "Solved by"
        else:
            edges, edge_label = node.get("obstacles"), "Addresses"
        items = "".join(
            f'<li><a href="/topic/{escape(e["slug"])}">{escape(squeeze(e["title"]))}</a></li>'
            for e in edges or []
            if e.get("slug") in nodes
        )
        return (
            '<article class="map-row">'
            f'<div class="map-obstacle"><span class="map-tag">{escape(KIND_LABEL[node["kind"]])}</span>'
            f'<h3><a href="/topic/{escape(slug)}">{escape(squeeze(node.get("title")) or slug)}</a></h3>'
            f'<p class="map-summary">{escape(clip(squeeze(node.get("summary")), 180))}</p>'
            f"{wiki_map_row_meta(node, links)}</div>"
            f'<div class="map-solutions"><span class="map-tag">{edge_label}</span>'
            + (f"<ul>{items}</ul>" if items else '<p class="map-none">No linked pages yet.</p>')
            + "</div></article>"
        )

    # A problem reads the same here and in the home page's row.
    phrases = {p.area: locales.ui(locales.DEFAULT)[p.phrase] for p in home_sections.PROBLEMS}
    blocks: list[str] = []
    legend_links: list[str] = []
    for area in areas:
        slugs = [*(area.get("obstacles") or []), *(area.get("solutions") or [])]
        rows = [row(nodes[slug]) for slug in slugs if slug in nodes]
        if rows:
            label = squeeze(area.get("label")) or area.get("area") or ""
            anchor = f"area-{_slugify_area(area.get('area') or label)}"
            n = len(rows)
            phrase = phrases.get(area.get("area")) or label
            legend_links.append(f'<li><a href="#{escape(anchor)}">{escape(phrase)}</a></li>')
            blocks.append(
                f'<section class="map-area" id="{escape(anchor)}">'
                f'<div class="map-area-head"><h2>{escape(phrase)}</h2>'
                f'<span class="map-area-meta">{escape(label)} · {n} topic{"" if n == 1 else "s"}</span></div>'
                f'{"".join(rows)}</section>'
            )
    n_topics = len(nodes)

    legend = ""
    if legend_links:
        legend = (
            f'<nav class="map-legend" aria-labelledby="map-problems"><h3 id="map-problems">{escape(locales.ui(locales.DEFAULT)["problems.title"])}</h3>'
            f'<ul>{"".join(legend_links)}</ul></nav>'
        )

    latest = [e for e in (wiki.get("latest_entries") or []) if e.get("topic") in nodes]
    recent = ""
    if latest:
        recent = (
            '<section class="map-recent" id="recently-filed">'
            '<h2>Recently filed</h2>'
            '<p class="map-recent-lede">The newest developments added across every topic. '
            "Each links to its dated entry, with sources.</p>"
            + wiki_latest_list(latest[:WIKI_LATEST_ON_MAP], with_topic=True)
            + "</section>"
        )
    body = (
        '<div class="map">'
        '<section class="wiki-hero">'
        '<p class="wiki-kicker">Agent engineering</p>'
        '<h2 class="wiki-headline">The essential know-how for production-grade agents</h2>'
        '<p class="wiki-thesis">Pick the problem you have. Each page shows what teams do about it, '
        'with the source of every claim.</p>'
        f'<p class="wiki-readout">{len(blocks)} problem{"" if len(blocks) == 1 else "s"}'
        f'<span class="sep">·</span>{n_topics} topic{"" if n_topics == 1 else "s"}</p>'
        f"{legend}</section>"
        + ("\n".join(blocks) or "<p>No topics yet.</p>")
        + recent
        + "</div>"
    )
    return body


def render_map_page(base_url: str, wiki: dict, links: topic_links.TopicLinks) -> bool:
    """Render web/map.html. False if there are no nodes."""
    body = wiki_map_body(wiki, links)
    if body is None:
        return False

    canonical = f"{base_url}/map"
    description = (
        "The essential know-how for production-grade agents — memory, "
        "reliability, tool use, cost, and more — every problem area linked to "
        "the solutions the field uses, with source articles."
    )
    html = render_page(
        title="Agent Know-How — the essentials for production-grade agents",
        description=description,
        canonical=canonical,
        published=None,
        h1="Agent Know-How",
        meta_line="",
        json_href="/api/topics",
        archive="",
        recap_title="Agent engineering: obstacles & solutions",
        recap_range="",
        title_html="<!-- hero is inside the .map body -->",
        intro_html="",
        body_html=body,
        extra_css=WIKI_PAGE_CSS,
        json_ld=[
            breadcrumb_node(base_url, [("Home", "/"), ("Agent Know-How", "/map")]),
        ],
    )
    (WEB_DIR / "map.html").write_text(html, encoding="utf-8")
    return True


FOUNDATION_KIND_LABELS = {
    "theory-paper": "Theory",
    "benchmark-result": "Benchmark",
    "production-field-report": "Field report",
    "primary-doc": "Primary doc",
    "editorial-inference": "Editorial",
    "story": "Source story",
    "storyline": "Storyline",
}


FOUNDATIONS_PAGE_CSS = """\
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    code {
      font-family: var(--font-code); font-size: 0.85em;
      padding: 0.12rem 0.3rem; background: var(--brief-wash, var(--card));
      border: 1px solid var(--border); border-radius: 4px; color: var(--fg); }
    #meta { font-family:var(--font-mono); font-size:.8125rem; letter-spacing:.03em; }
    .foundations-hero { margin:2.3rem 0 1.8rem; }
    .foundations-kicker { margin:0 0 .55rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--accent); }
    .foundations-headline { margin:0; max-width:25ch; font-family:var(--font-display);
      font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); font-size:var(--title-size); }
    .foundations-thesis { max-width:48rem; margin:1rem 0 0; font-size:1.02rem; line-height:calc(1.65 + var(--lead, 0)); }
    .foundations-readout { margin:1rem 0 0; font-family:var(--font-mono);
      font-size:.75rem; letter-spacing:.04em; color:var(--muted); }
    .foundations-readout .on { color:var(--signal); }
    .foundations-readout .sep { color:var(--separator); margin:0 .45rem; }

    .foundation-cluster { margin:2.2rem 0 0; border-top:2px solid var(--fg); }
    .foundation-cluster h2 { margin:.7rem 0 .35rem; font-family:var(--font-display);
      font-size:1.5rem; line-height:calc(1.2 + var(--lead, 0)); }
    .foundation-list { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; }
    .foundation-card { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:1rem;
      padding:1rem 0; border-bottom:1px solid var(--border); }
    .foundation-card h3 { margin:0 0 .35rem; font-family:var(--font-display);
      font-size:1.35rem; line-height:calc(1.25 + var(--lead, 0)); }
    .foundation-card h3 a { color:inherit; text-decoration:none; }
    .foundation-card h3 a:hover { color:var(--accent); }
    .foundation-card p { margin:0; color:var(--muted); font-size:.9375rem; line-height:calc(1.55 + var(--lead, 0)); }
    .foundation-card-meta { align-self:start; font-family:var(--font-mono);
      font-size: .8125rem; letter-spacing: 0; text-transform: none; color:var(--accent); white-space:nowrap; }

    .foundation-lead { max-width:46rem; margin:.4rem 0 0; font-size:1.16rem; line-height:calc(1.55 + var(--lead, 0)); }
    .foundation-lead p { margin:0; }
    .foundation-xlinks { display:grid; grid-template-columns:repeat(auto-fit,minmax(15rem,1fr)); gap:1.3rem 2rem;
      margin:1.5rem 0 0; padding:1.05rem 1.15rem; border: 1px solid var(--border); background:var(--brief-wash); border-radius: 12px; }
    .foundation-xlabel { display:block; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--label);
      margin:0 0 .55rem; }
    .foundation-xlinks ul { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.45rem; }
    .foundation-xlinks li { font-size:1rem; line-height:calc(1.4 + var(--lead, 0)); }
    .foundation-xlinks a { text-decoration:none; font-weight:600; }
    .foundation-xlinks a:hover { text-decoration:underline; }

    .foundation-section { display:grid; grid-template-columns:minmax(10rem,.34fr) minmax(0,1.66fr);
      gap:.4rem 2.2rem; padding:1.55rem 0; border-bottom:1px solid var(--border); }
    .foundation-section:first-of-type { border-top:1px solid var(--border); margin-top:1.8rem; }
    .foundation-rail { font-family:var(--font-mono); font-size: .8125rem; font-weight:700;
      letter-spacing: 0; text-transform: none; color:var(--label); line-height:calc(1.4 + var(--lead, 0)); }
    .foundation-prose { min-width:0; max-width:46rem; }
    .foundation-prose p { margin:0 0 .9rem; font-size:1rem; line-height:calc(1.67 + var(--lead, 0)); }
    .foundation-prose p:last-child { margin-bottom:0; }
    .foundation-prose ul, .foundation-prose ol:not(.foundation-new-list) { margin:.1rem 0 0; padding-left:1.1rem; }
    .foundation-prose li { margin:.45rem 0; line-height:calc(1.58 + var(--lead, 0)); }
    .foundation-prose strong { font-weight:650; }
    .foundation-evidence .foundation-rail { color:var(--muted); }
    .foundation-evidence-list { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.7rem; }
    .foundation-evidence-list li { font-size:.9375rem; line-height:calc(1.45 + var(--lead, 0)); }
    .foundation-evidence-list a { text-decoration:none; font-weight:650; }
    .foundation-evidence-list a:hover { text-decoration:underline; }
    .foundation-evidence-kind { display:inline-flex; margin:0 .45rem 0 0; font-family:var(--font-mono);
      font-size: .8125rem; color:var(--accent); letter-spacing: 0; text-transform: none; }
    .foundation-evidence-tier { display:inline; color:var(--muted); font-family:var(--font-mono);
      font-size:.75rem; margin-left:.35rem; }
    .foundation-evidence-list li { scroll-margin-top:5rem; padding:.2rem 0; }
    .foundation-evidence-list li:target { background:var(--brief-wash);
      box-shadow:-.7rem 0 0 var(--brief-wash), .7rem 0 0 var(--brief-wash); }
    .foundation-evidence-list p { margin:.3rem 0 0; color:var(--fg); font-size:.9375rem; line-height:calc(1.55 + var(--lead, 0)); }
    .foundation-evidence-meta { display:block; margin:.15rem 0 0; font-family:var(--font-mono);
      font-size:.75rem; color:var(--muted); }
    .foundation-evidence-meta a { font-weight:400; color:var(--muted); text-decoration:underline; }
    .foundation-new-list, .foundations-recent ol { margin:0; padding:0; list-style:none;
      display:flex; flex-direction:column; gap:.45rem; }
    .foundation-new-list li, .foundations-recent li { display:grid; grid-template-columns:6.6rem minmax(0,1fr);
      gap:.8rem; font-size:1rem; line-height:calc(1.4 + var(--lead, 0)); }
    .foundation-new-list time, .foundations-recent time { font-family:var(--font-mono);
      font-size:.75rem; color:var(--muted); padding-top:.18rem; white-space:nowrap; }
    .foundation-new-list a, .foundations-recent a { font-weight:600; text-decoration:none; }
    .foundation-new-list a:hover, .foundations-recent a:hover { text-decoration:underline; }
    .foundations-recent { margin:1.6rem 0 0; padding:1.05rem 1.15rem; border: 1px solid var(--border);
      background:var(--brief-wash); border-radius: 12px; }
    .foundations-recent h2 { margin:0 0 .8rem; font-family:var(--font-display);
      font-size:1.3rem; line-height:calc(1.25 + var(--lead, 0)); }
    .fr-concept { display:block; font-family:var(--font-mono); font-size: .8125rem;
      letter-spacing: 0; text-transform: none; color:var(--warm); margin:0 0 .1rem; }
    button:focus-visible, a:focus-visible, select:focus-visible {
      outline:3px solid color-mix(in srgb,var(--accent) 50%,transparent); outline-offset:3px; }
    @media (max-width:620px) {
      main { padding-left:1rem; padding-right:1rem; }
      .foundation-new-list li, .foundations-recent li { grid-template-columns:1fr; gap:.1rem; }
      .foundation-card { grid-template-columns:1fr; gap:.45rem; }
      .foundation-card-meta { white-space:normal; }
      .foundation-section { grid-template-columns:1fr; gap:.5rem; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
"""


def load_foundations() -> dict:
    data = load_json(FOUNDATIONS_DIR / "index.json") or {}
    if not isinstance(data, dict):
        return {"clusters": [], "concepts": {}}
    data.setdefault("clusters", [])
    data.setdefault("concepts", {})
    return data


def foundation_evidence_anchor(ev: dict) -> str:
    return "ev-" + re.sub(r"[^a-z0-9-]+", "-", str(ev.get("id") or "").lower()).strip("-")


def foundations_recent_evidence(foundations: dict) -> str:
    """/foundations 'Recently added evidence': newest sources across concepts."""
    concepts = foundations.get("concepts") or {}
    rows = []
    for ev in (foundations.get("recent_evidence") or [])[:8]:
        slug = str(ev.get("concept") or "")
        if slug not in concepts:
            continue
        kind = FOUNDATION_KIND_LABELS.get(str(ev.get("kind") or ""), "")
        href = f"/foundations/{escape(slug)}#{escape(foundation_evidence_anchor(ev))}"
        rows.append(
            f'<li><time datetime="{escape(str(ev.get("added") or ""))}">'
            f'{escape(wiki_short_date(ev.get("added")))}</time>'
            f'<span><span class="fr-concept">{escape(squeeze(ev.get("concept_title")) or slug)}</span>'
            f'<a href="{href}">{escape(squeeze(ev.get("title")))}</a>'
            + (f' <span class="foundation-evidence-kind">{escape(kind)}</span>' if kind else "")
            + "</span></li>"
        )
    if not rows:
        return ""
    return (
        '<section class="foundations-recent" id="recent-evidence">'
        "<h2>Recently added evidence</h2>"
        f'<ol>{"".join(rows)}</ol></section>'
    )


def foundations_index_body(foundations: dict) -> str | None:
    concepts = foundations.get("concepts") or {}
    clusters = foundations.get("clusters") or []
    if not concepts:
        return None

    blocks = []
    for cluster in clusters:
        rows = []
        for slug in cluster.get("concepts") or []:
            concept = concepts.get(slug)
            if not concept:
                continue
            title = squeeze(concept.get("title")) or slug
            summary = clip(squeeze(concept.get("summary")), 220)
            evidence_count = len(concept.get("evidence") or [])
            updated = str(concept.get("updated") or "")[:10]
            meta = f'{evidence_count} source{"" if evidence_count == 1 else "s"}'
            if updated:
                meta += f'<br>updated {escape(wiki_short_date(updated))}'
            rows.append(
                '<li class="foundation-card">'
                f'<div><h3><a href="/foundations/{escape(slug)}">{escape(title)}</a></h3>'
                f'<p>{escape(summary)}</p></div>'
                f'<span class="foundation-card-meta">{meta}</span>'
                "</li>"
            )
        if rows:
            label = squeeze(cluster.get("label")) or cluster.get("slug") or "Cluster"
            blocks.append(
                '<section class="foundation-cluster">'
                f'<h2>{escape(label)}</h2>'
                f'<ul class="foundation-list">{"".join(rows)}</ul>'
                "</section>"
            )

    body = (
        '<div class="foundations">'
        '<section class="foundations-hero">'
        '<p class="foundations-kicker">Agent Builder Foundations</p>'
        '<h2 class="foundations-headline">Mechanisms behind reliable agents</h2>'
        '<p class="foundations-thesis">Durable explanations for builders who want to understand why a prompt, '
        'retrieval setup, tool call, memory system, or eval behaves the way it does. Each page separates '
        'paper-backed mechanisms, benchmark results, field reports, and LLM Digest synthesis.</p>'
        f'<p class="foundations-readout"><span class="on">{len(concepts)} concept{"" if len(concepts) == 1 else "s"}</span>'
        f'<span class="sep">·</span>{len(blocks)} cluster{"" if len(blocks) == 1 else "s"}'
        '<span class="sep">·</span>evidence-tiered</p>'
        '</section>'
        + foundations_recent_evidence(foundations)
        + ("\n".join(blocks) or "<p>No Foundation concepts yet.</p>")
        + "</div>"
    )
    return body


def foundation_concept_hero(concept: dict) -> str:
    title = squeeze(concept.get("title")) or concept.get("slug", "")
    bits = ['<span class="on">Concept</span>']
    if concept.get("cluster_label"):
        bits.append(escape(str(concept["cluster_label"])))
    if concept.get("math_depth"):
        bits.append(f'math {escape(str(concept["math_depth"]).replace("-", " "))}')
    evidence = concept.get("evidence") or []
    if evidence:
        bits.append(f"{len(evidence)} source{'' if len(evidence) == 1 else 's'}")
    updated = (iso_or_none(concept.get("updated")) or str(concept.get("updated") or ""))[:10]
    if updated:
        bits.append(f"updated {escape(updated)}")
    readout = '<span class="sep">·</span>'.join(bits)
    return (
        '<section class="foundations-hero">'
        '<p class="foundations-kicker">Agent foundations</p>'
        f'<h2 class="foundations-headline">{escape(title)}</h2>'
        f'<p class="foundations-readout">{readout}</p>'
        "</section>"
    )


def render_foundation_body(concept: dict) -> str:
    parts: list[str] = []
    sections = concept.get("sections") or []
    lead_html = ""
    body_sections = []
    for sec in sections:
        heading = squeeze(sec.get("heading"))
        html = sec.get("html") or ""
        if not html:
            continue
        if not lead_html and heading.lower() == "builder consequence":
            lead_html = html
        else:
            body_sections.append((heading, html))
    if lead_html:
        parts.append(f'<div class="foundation-lead">{lead_html}</div>')

    xgroups = []
    topics = concept.get("related_topics") or []
    if topics:
        lis = "".join(
            f'<li><a href="/topic/{escape(t["slug"])}">{escape(squeeze(t["title"]))}</a></li>'
            for t in topics
        )
        xgroups.append(
            '<div><span class="foundation-xlabel">Related map topics</span>'
            f"<ul>{lis}</ul></div>"
        )
    storylines = concept.get("related_storylines") or []
    if storylines:
        lis = "".join(
            f'<li><a href="/storyline/{escape(sl["slug"])}"><span class="ico ico-trending-up" aria-hidden="true"></span> {escape(squeeze(sl["label"]))}</a></li>'
            for sl in storylines
        )
        xgroups.append(
            '<div><span class="foundation-xlabel">Tracked in storylines</span>'
            f"<ul>{lis}</ul></div>"
        )
    if xgroups:
        parts.append(f'<aside class="foundation-xlinks">{"".join(xgroups)}</aside>')

    evidence = concept.get("evidence") or []
    dated = [ev for ev in evidence if ev.get("added")]
    if dated:
        lis = "".join(
            f'<li><time datetime="{escape(str(ev["added"]))}">{escape(wiki_short_date(ev["added"]))}</time>'
            f'<a href="#{escape(foundation_evidence_anchor(ev))}">'
            f'{escape(squeeze(ev.get("title")) or str(ev.get("id")))}</a></li>'
            for ev in dated[:3]
        )
        parts.append(
            '<section class="foundation-section foundation-new">'
            '<div class="foundation-rail">What\'s new in the evidence</div>'
            f'<div class="foundation-prose"><ol class="foundation-new-list">{lis}</ol></div>'
            "</section>"
        )

    for heading, html in body_sections:
        # The source ledger below is the only place study detail lives.
        parts.append(
            '<section class="foundation-section">'
            f'<div class="foundation-rail">{escape(heading)}</div>'
            f'<div class="foundation-prose">{html}</div>'
            "</section>"
        )

    if evidence:
        items = []
        for ev in evidence:
            kind = str(ev.get("kind") or "")
            kind_label = FOUNDATION_KIND_LABELS.get(kind, kind)
            tier = squeeze(ev.get("tier"))
            title = squeeze(ev.get("title")) or ev.get("id") or "Evidence"
            note = squeeze(ev.get("note"))
            if kind == "story" and ev.get("sid"):
                title_html = f'<a href="/story/{escape(str(ev["sid"]))}">{escape(title)}</a>'
            elif kind == "storyline" and ev.get("slug"):
                title_html = f'<a href="/storyline/{escape(str(ev["slug"]))}">{escape(title)}</a>'
            elif ev.get("url"):
                title_html = f'<a href="{escape(str(ev["url"]))}" target="_blank" rel="noopener">{escape(title)}</a>'
            else:
                title_html = escape(title)
            note_html = f'<p>{escape(note)}</p>' if note else ""
            meta_bits = []
            if ev.get("added"):
                meta_bits.append(
                    f'<time datetime="{escape(str(ev["added"]))}">added {escape(wiki_short_date(ev["added"]))}</time>'
                )
            if kind != "story" and ev.get("sid"):
                meta_bits.append(f'<a href="/story/{escape(str(ev["sid"]))}">in the feed</a>')
            meta_html = (
                f'<span class="foundation-evidence-meta">{" · ".join(meta_bits)}</span>' if meta_bits else ""
            )
            items.append(
                f'<li id="{escape(foundation_evidence_anchor(ev))}">'
                f'<span class="foundation-evidence-kind">{escape(kind_label)}</span>{title_html}'
                f'<span class="foundation-evidence-tier">{escape(tier)}</span>'
                f"{meta_html}{note_html}</li>"
            )
        parts.append(
            '<section class="foundation-section foundation-evidence" id="evidence">'
            f'<div class="foundation-rail">Evidence · {len(evidence)} source{"" if len(evidence) == 1 else "s"}'
            "<br>newest first</div>"
            f'<ol class="foundation-evidence-list">{"".join(items)}</ol>'
            "</section>"
        )

    return f'<div class="foundation-concept">{chr(10).join(parts)}</div>'


def foundation_page_html(
    base_url: str,
    slug: str,
    concept: dict,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> str:
    title = squeeze(concept.get("title")) or slug
    description = clip(squeeze(concept.get("summary")) or title, 250)
    canonical = f"{base_url}/foundations/{slug}"
    source_path = f"/foundations/{slug}"
    return render_page(
        title=f"{title} — Agent Builder Foundations",
        description=description,
        canonical=canonical,
        published=None,
        h1="Foundations",
        meta_line="Evidence-tiered mechanisms for agent builders",
        json_href=f"/api/foundations?slug={quote(slug)}",
        archive="",
        recap_title=title,
        recap_range="",
        title_html=foundation_concept_hero(concept),
        intro_html="<!-- intro is inside the foundation concept hero -->",
        body_html=render_foundation_body(concept),
        extra_css=FOUNDATIONS_PAGE_CSS,
        json_ld=[
            article_node(
                type_="Article",
                title=title,
                description=description,
                canonical=canonical,
                published=None,
                base_url=base_url,
            ),
            breadcrumb_node(
                base_url,
                [("Home", "/"), ("Foundations", "/foundations"), (title, f"/foundations/{slug}")],
            ),
        ],
        alternate_links=alternate_links_for_path(base_url, source_path, i18n_pages),
        language_links=language_links_for_path(source_path, i18n_pages),
    )


def render_foundation_pages(
    base_url: str,
    foundations: dict,
    i18n_pages: dict[str, list[dict]] | None = None,
) -> list[tuple[str, str | None]]:
    concepts = foundations.get("concepts") or {}
    out_dir = WEB_DIR / "foundations"
    sitemap_entries: list[tuple[str, str | None]] = []
    written: set[str] = set()
    for slug, concept in concepts.items():
        if not SLUG_RE.match(slug):
            continue
        updated = iso_or_none(concept.get("updated")) or concept.get("updated") or None
        html = foundation_page_html(base_url, slug, concept, i18n_pages)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{slug}.html").write_text(html, encoding="utf-8")
        written.add(f"{slug}.html")
        sitemap_entries.append((slug, (updated or "")[:10] or None))
    prune_orphans(out_dir, SLUG_HTML_RE, written)
    sitemap_entries.sort(key=lambda t: t[0])
    return sitemap_entries


def render_foundations_page(base_url: str, foundations: dict) -> bool:
    body = foundations_index_body(foundations)
    if body is None:
        return False
    canonical = f"{base_url}/foundations"
    description = (
        "Evidence-tiered explanations of LLM and agent-system mechanisms for "
        "software engineers building reliable agents."
    )
    html = render_page(
        title="Foundations: how agent building works",
        description=description,
        canonical=canonical,
        published=None,
        h1="Foundations",
        meta_line="Mechanisms, math intuition, evidence, and application",
        json_href="/api/foundations",
        archive="",
        recap_title="Foundations",
        recap_range="",
        title_html="<!-- hero is inside the .foundations body -->",
        intro_html="<!-- intro is inside the .foundations body -->",
        body_html=body,
        extra_css=FOUNDATIONS_PAGE_CSS,
        json_ld=[
            breadcrumb_node(base_url, [("Home", "/"), ("Foundations", "/foundations")]),
        ],
    )
    (WEB_DIR / "foundations.html").write_text(html, encoding="utf-8")
    return True


# ---------------------------------------------------------------------------
# Model detail pages (/models/<slug>) - one static page per distinct
# `url_slug` in data/models/latest.json. `url_slug` is assigned per BASE
# MODEL (pipeline/collect_models.py::assign_url_slugs): every reasoning-
# effort variant of the same underlying model shares one `url_slug` and an
# identical `frontier` dict, so this renderer groups rows by `url_slug`
# before building a page - one page per real model, not per catalog row.
# See docs/design-docs/decision-log.md, 2026-08-16, for the url_slug/
# frontier contract this depends on.
# ---------------------------------------------------------------------------

MODELS_DIR = ROOT / "data" / "models"

# Labels for the blended composites (~0-100 "index" scale) this page still
# renders. BENCHMARK_LABELS below covers metrics on the raw 0-1 "fraction"
# scale. It is a one-entry map today because Artificial Analysis's
# v2 Free endpoint - the only AA source the collector reads - carries no
# per-benchmark scores, so a model's `benchmarks` dict is always empty and no
# surface renders one (2026-10-24 cleanup; the legacy endpoint that still
# served them retires 2026-11-04 and was deliberately not dual-sourced). A
# future benchmark-sourced frontier metric still labels itself through
# `benchmark_label`'s titlecased fallback without an entry here.
INDEX_METRIC_LABELS = {
    "aa_intelligence_index": "AA intelligence index",
}
# Reader-facing metrics Artificial Analysis no longer updates. Older committed
# artifacts still carry them (including a `frontier.aa_coding_index` block
# computed before 2026-10-24); the renderer skips them so a cached artifact
# can never resurrect a retired column or frontier claim.
RETIRED_INDEX_METRICS = frozenset({"aa_coding_index"})
BENCHMARK_LABELS = {
    "deepswe_pass_at_1": "DeepSWE pass@1 (agentic coding)",
}
VARIANT_LABEL_TEXT = {
    "low": "Low effort",
    "medium": "Medium effort",
    "high": "High effort",
    "xhigh": "Extra-high effort",
    "max": "Max effort",
    "minimal": "Minimal effort",
    "thinking": "Thinking",
    "thinking-minimal": "Thinking (minimal)",
    "non-thinking": "Non-thinking",
    "non-reasoning": "Non-reasoning",
    "reasoning": "Reasoning",
}
# Human-readable explanation of what a `frontier` entry's `cost_basis` KIND
# of cost actually is, keyed by the raw value config/models.yaml's
# `frontier_metrics` writes. This label is the ONLY place that caveat is
# spelled out; a new cost basis only needs an entry added here, never prose
# changed elsewhere - the page corrects itself automatically.
COST_BASIS_LABELS = {
    "per_token_price_proxy": "blended per-1M-token price, 3:1 input/output; not a measured per-task cost",
    "measured_per_task": "measured USD per task",
}


def benchmark_label(key: str) -> str:
    return (
        INDEX_METRIC_LABELS.get(key)
        or BENCHMARK_LABELS.get(key)
        or squeeze(str(key or "")).replace("_", " ").title()
    )


def variant_label_text(value) -> str:
    key = str(value or "").strip().lower()
    if not key:
        return "Standard"
    return VARIANT_LABEL_TEXT.get(key) or squeeze(key.replace("-", " ")).capitalize()


def cost_basis_label(basis) -> str:
    basis = str(basis or "").strip()
    if not basis:
        return "a cost proxy of undisclosed basis"
    return COST_BASIS_LABELS.get(basis) or basis.replace("_", " ")


def fmt_index_value(value) -> str:
    """~0-100 blended-composite formatting - never rescaled, see fmt_fraction_pct."""
    if value is None:
        return "-"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "-"
    return f"{n:.1f}"


def fmt_fraction_pct(value) -> str:
    """0-1 raw-benchmark formatting as a percentage - never treated as the index scale."""
    if value is None:
        return "-"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "-"
    return f"{n * 100:.1f}%"


def fmt_model_price(value) -> str:
    if value is None:
        return "undisclosed"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "undisclosed"
    s = f"{n:.2f}"
    if n >= 10 and s.endswith(".00"):
        s = s[:-3]
    return f"${s}/1M"


def fmt_task_cost(value) -> str:
    """A MEASURED per-task dollar figure (DeepSWE's mean_cost_usd) - a
    different shape from fmt_model_price's per-1M-token wording, since this
    is a real cost to run one task, not a rate. Sub-dollar figures are
    common (e.g. $0.01 for a cheap model) and need 3 decimal places to stay
    honest rather than rounding to "$0.00"."""
    if value is None:
        return "undisclosed"
    try:
        n = float(value)
    except (TypeError, ValueError):
        return "undisclosed"
    return f"${n:.3f}" if n < 1 else f"${n:,.2f}"


def fmt_elo_value(value) -> str | None:
    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return f"{n:,.0f}"


def fmt_votes_value(value) -> str | None:
    if value is None:
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return f"{n:,}"


def model_metric_frontier(model: dict, key: str) -> dict | None:
    entry = (model.get("frontier") or {}).get(key)
    return entry if isinstance(entry, dict) else None


def group_models_by_url_slug(models: list[dict]) -> dict[str, list[dict]]:
    """Group catalog rows by `url_slug`, preserving each group's row order -
    every variant row of the same base model shares one `url_slug` (see
    module note above), so this is the one-page-per-real-model grouping."""
    groups: dict[str, list[dict]] = {}
    for m in models:
        if not isinstance(m, dict):
            continue
        slug = str(m.get("url_slug") or "")
        if not SLUG_RE.match(slug):
            continue
        groups.setdefault(slug, []).append(m)
    return groups


def model_completeness_score(m: dict) -> tuple:
    """Ranks how good a representative row is for a group's identity facts:
    real license/open_weights/official_url beats a row missing them, more
    joined sources beats fewer, and carrying LMArena/AA signal is a
    tiebreaker - never list position."""
    ident = sum(1 for f in ("license", "open_weights", "official_url") if m.get(f) is not None)
    sources_n = len(m.get("joined_sources") or [])
    has_elo = 1 if m.get("arena_elo_coding") is not None else 0
    has_aa = 1 if m.get("aa_intelligence_index") is not None else 0
    return (ident, sources_n, has_elo, has_aa)


def pick_primary_model(group: list[dict]) -> dict:
    """The one row that stands for a model everywhere: its detail page, the
    /models list and /models/compare. The highest intelligence index wins, then
    the most complete row (see model_completeness_score), then input order."""
    def rank(m: dict) -> tuple:
        index = m.get("aa_intelligence_index")
        return (-1 if index is None else index, model_completeness_score(m))

    return max(group, key=rank)


def mark_primary_models(models: list[dict]) -> None:
    """Stamp `primary` on each model's chosen row, the row both client pages
    read, so no page chooses for itself. Facts about the model rather than the
    effort level come from its most complete sibling when that row lacks them."""
    for group in group_models_by_url_slug(models).values():
        primary = pick_primary_model(group)
        primary["primary"] = True
        for field in ("license", "open_weights", "official_url", "release_date"):
            if primary.get(field) is None:
                known = [m for m in group if m.get(field) is not None]
                if known:
                    primary[field] = max(known, key=model_completeness_score)[field]
        # A variant the collector could not strip only ever lengthens the name.
        names = [m["display_name"] for m in group if m.get("display_name")]
        if names:
            primary["display_name"] = min(names, key=len)


def model_hero(primary: dict) -> str:
    title = squeeze(primary.get("display_name")) or squeeze(primary.get("name")) or str(primary.get("url_slug") or "")
    bits: list[str] = []
    org = squeeze(primary.get("organization"))
    bits.append(escape(org) if org else "undisclosed lab")
    if primary.get("open_weights") is True:
        bits.append("open weights")
    elif primary.get("open_weights") is False:
        bits.append("closed weights")
    license_ = squeeze(primary.get("license"))
    if license_:
        bits.append(escape(license_))
    release_date = squeeze(primary.get("release_date"))
    if release_date:
        bits.append(f"released {escape(fmt_long_date(release_date))}")
    readout = '<span class="sep">·</span>'.join(bits)
    official = safe_http_url(primary.get("official_url"))
    official_link = (
        f'<p class="md-official"><a href="{escape(official)}" target="_blank" rel="noopener" '
        f'data-track="model-official-link">Official site &#8599;</a></p>'
        if official != "#"
        else ""
    )
    return (
        '<section class="md-hero">'
        '<p class="md-kicker">Models</p>'
        f'<h2 class="md-headline">{escape(title)}</h2>'
        f'<p class="md-readout">{readout}</p>'
        f"{official_link}"
        "</section>"
    )


def model_frontier_section(primary: dict, primary_by_slug: dict[str, dict]) -> str:
    """The reason this page exists: state plainly, per metric this model has,
    whether it is on the price/capability frontier - and when it is not, name
    the cheaper-or-equal, at-least-as-capable models that beat it
    (`dominated_by`, already resolved to per-base-model `url_slug`s)."""
    frontier = {
        key: entry
        for key, entry in (primary.get("frontier") or {}).items()
        if key not in RETIRED_INDEX_METRICS and isinstance(entry, dict)
    }
    if not frontier:
        return (
            '<section class="md-section md-frontier">'
            '<div class="md-rail">Frontier position</div>'
            '<div class="md-prose"><p>Not enough paired price and capability data exists yet to '
            "place this model on the price/capability frontier.</p></div>"
            "</section>"
        )
    items = []
    for key in sorted(frontier.keys(), key=lambda k: (k not in INDEX_METRIC_LABELS, k)):
        entry = frontier[key]
        label = benchmark_label(key) + " (" + cost_basis_label(entry.get("cost_basis")) + ")"
        on = bool(entry.get("on_frontier"))
        if on:
            items.append(
                '<li class="md-frontier-item md-frontier-on"><span class="badge">On frontier</span> '
                f"{escape(label)} - no tracked model currently beats it on both price and capability.</li>"
            )
            continue
        dominators = [str(s) for s in entry.get("dominated_by") or [] if s]
        links = []
        for slug in dominators:
            other = primary_by_slug.get(slug)
            name = squeeze(other.get("display_name")) if other else ""
            links.append(f'<a href="/models/{escape(slug)}">{escape(name or slug)}</a>')
        links_html = ", ".join(links) if links else "other tracked models"
        verb = "is" if len(links) == 1 else "are"
        items.append(
            '<li class="md-frontier-item md-frontier-off"><span class="badge badge-off">Behind frontier</span> '
            f"{escape(label)} - {links_html} {verb} priced the same or lower and at least as capable.</li>"
        )
    return (
        '<section class="md-section md-frontier">'
        '<div class="md-rail">Frontier position</div>'
        f'<div class="md-prose"><ul class="md-frontier-list">{"".join(items)}</ul></div>'
        "</section>"
    )


MODEL_CHART_JS = """\
    (function () {
      var root = document.getElementById('modelChartRoot');
      if (!root) return;
      var slug = root.dataset.urlSlug;
      // Fixed axes: DeepSWE is the only source with a MEASURED per-task
      // cost, so it is the only pairing honest enough to plot a Pareto
      // frontier over - see config/models.yaml's frontier_metrics and the
      // 2026-08-17 decision log entry. Unlike the old per-token-price
      // chart, this is no longer a configurable metric toggle.
      var capField = 'deepswe_pass_at_1';
      var costField = 'deepswe_cost_per_task_usd';
      var metricLabel = 'DeepSWE pass@1 (agentic coding)';

      function esc(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
          return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
        });
      }
      function fmtCost(v) {
        if (v === null || v === undefined) return 'undisclosed';
        var n = Number(v);
        if (!isFinite(n)) return 'undisclosed';
        return n < 1 ? '$' + n.toFixed(3) : '$' + n.toFixed(2);
      }
      function fmtPct(v) {
        if (v === null || v === undefined) return '-';
        var n = Number(v);
        if (!isFinite(n)) return '-';
        return (n * 100).toFixed(1) + '%';
      }
      function isLocal() {
        return /^(127\\.0\\.0\\.1|localhost)$/.test(location.hostname);
      }

      function draw(data) {
        var models = Array.isArray(data.models) ? data.models : [];
        var hasPoint = models.some(function (m) { return m && m.url_slug === slug; });
        if (!hasPoint) {
          root.innerHTML = '<p class="muted">Chart unavailable: this model is no longer in the tracked catalog.</p>';
          return;
        }
        var priced = models.filter(function (m) {
          return m && m[costField] !== null && m[costField] !== undefined &&
            m[capField] !== null && m[capField] !== undefined;
        });
        if (!priced.length) {
          root.innerHTML = '<p class="muted">Not enough tracked models report both a measured per-task cost and this metric to draw a chart.</p>';
          return;
        }
        // One point per MODEL, not per catalog row. Both sources publish a row
        // per reasoning-effort variant, and every variant of a model carries
        // the same price, so plotting rows drew a vertical stack of points at
        // one X - and because frontier membership is a model-level fact, every
        // variant in that stack rendered as "on frontier" even though a
        // sibling at the same price strictly beats it. Keep the best variant
        // on the active metric, matching how the ranked list and the detail
        // page collapse variants everywhere else.
        // For a model ON the frontier, plot the variant that actually
        // qualified (compute_frontier records it) rather than the highest-
        // capability one: GPT-5.6 Sol qualifies at $3.47/task but its best
        // -scoring run costs $8.39, and plotting the latter put the point at
        // a cost the frontier claim was never based on. Everything else keeps
        // its best-capability representative.
        var bestBySlug = {};
        priced.forEach(function (m) {
          var entry = m.frontier && m.frontier[capField];
          var qualifies = entry && entry.on_frontier === true
            && entry.qualifying_variant !== null && entry.qualifying_variant !== undefined
            && m.variant_label === entry.qualifying_variant;
          if (qualifies) { bestBySlug[m.url_slug] = m; return; }
          var cur = bestBySlug[m.url_slug];
          if (cur) {
            var curEntry = cur.frontier && cur.frontier[capField];
            var curQualifies = curEntry && curEntry.on_frontier === true
              && cur.variant_label === curEntry.qualifying_variant;
            if (curQualifies) return;
          }
          if (!cur || m[capField] > cur[capField]) bestBySlug[m.url_slug] = m;
        });
        var points = Object.keys(bestBySlug).map(function (k) {
          var m = bestBySlug[k];
          return { slug: m.url_slug, price: m[costField], capability: m[capField], model: m };
        });
        // Frontier membership comes from the SERVER's answer
        // (compute_frontier -> model.frontier[capField].on_frontier), never a
        // second client-side derivation. The two used different algorithms -
        // the server checks true Pareto domination across every variant, this
        // file walked only each model's best-capability point - so they could
        // disagree and print "On frontier" above a point drawn as dominated.
        // The step line is then drawn through those same server-chosen points,
        // skipping any that would make it run backwards, so the staircase
        // stays monotone even if the representative point is not the exact
        // variant that qualified.
        var frontierSlugs = {};
        points.forEach(function (p) {
          var entry = p.model && p.model.frontier && p.model.frontier[capField];
          if (entry && entry.on_frontier === true) frontierSlugs[p.slug] = true;
        });
        var frontier = points
          .filter(function (p) { return frontierSlugs[p.slug]; })
          .sort(function (a, b) { return a.price - b.price; })
          .reduce(function (acc, p) {
            if (!acc.length || p.capability > acc[acc.length - 1].capability) acc.push(p);
            return acc;
          }, []);

        var W = 720, H = 380, marginL = 56, marginR = 20, marginT = 16, marginB = 40;
        var plotW = W - marginL - marginR, plotH = H - marginT - marginB;
        var prices = points.map(function (p) { return p.price; });
        var caps = points.map(function (p) { return p.capability; });
        var minPrice = Math.min.apply(null, prices), maxPrice = Math.max.apply(null, prices);
        var minCap = Math.min.apply(null, caps), maxCap = Math.max.apply(null, caps);
        var capPad = (maxCap - minCap) * 0.08 || 0.05;
        var capLo = Math.max(0, minCap - capPad), capHi = Math.min(1, maxCap + capPad);
        var logMin = Math.log10(Math.max(minPrice * 0.7, 0.001));
        var logMax = Math.log10(maxPrice * 1.3);
        var x = function (price) { return marginL + ((Math.log10(price) - logMin) / (logMax - logMin)) * plotW; };
        var y = function (cap) { return marginT + plotH - ((cap - capLo) / (capHi - capLo)) * plotH; };

        var frontierPts = points.filter(function (p) { return frontierSlugs[p.slug]; })
          .sort(function (a, b) { return a.price - b.price; });
        var frontierPath = '';
        frontierPts.forEach(function (p, i) {
          var px = x(p.price), py = y(p.capability);
          if (i === 0) { frontierPath += 'M ' + px + ' ' + py; }
          else {
            var prevY = y(frontierPts[i - 1].capability);
            frontierPath += ' L ' + px + ' ' + prevY + ' L ' + px + ' ' + py;
          }
        });

        var shapes = points.map(function (p) {
          var isThis = p.slug === slug;
          var isFrontier = !!frontierSlugs[p.slug];
          var px = x(p.price), py = y(p.capability);
          var r = isThis ? 7 : 4;
          var fill = isThis ? 'var(--accent)' : (isFrontier ? 'var(--signal)' : 'var(--muted)');
          var ring = isThis
            ? '<circle cx="' + px + '" cy="' + py + '" r="' + (r + 4) + '" fill="none" stroke="var(--accent)" stroke-width="2"></circle>'
            : '';
          var titleText = esc((p.model.display_name || p.model.name || '') + ' - ' + fmtCost(p.price) + ' - ' + fmtPct(p.capability));
          return ring + '<circle class="md-point" tabindex="0" cx="' + px + '" cy="' + py + '" r="' + r +
            '" fill="' + fill + '" stroke="var(--card)" stroke-width="1"><title>' + titleText + '</title></circle>';
        }).join('');

        root.innerHTML =
          '<p class="muted md-chart-caption">Measured cost per task, DeepSWE (log scale, X) vs. ' + esc(metricLabel) +
          ' (Y). This is a real measured cost to run the task, not a per-token price estimate. ' +
          'The larger ringed point is this model.</p>' +
          '<div class="mr-chart-wrap"><svg viewBox="0 0 ' + W + ' ' + H +
          '" role="img" aria-label="Measured cost per task versus ' + esc(metricLabel) + ' chart with this model highlighted">' +
          '<line class="mr-axis-line" x1="' + marginL + '" y1="' + marginT + '" x2="' + marginL + '" y2="' + (marginT + plotH) + '"></line>' +
          '<line class="mr-axis-line" x1="' + marginL + '" y1="' + (marginT + plotH) + '" x2="' + (W - marginR) + '" y2="' + (marginT + plotH) + '"></line>' +
          '<path class="mr-frontier-path" d="' + frontierPath + '"></path>' +
          shapes +
          '</svg></div>';
      }

      fetch('/models-data.json')
        .then(function (res) {
          if (res.status === 404 && isLocal()) return fetch('/data/models/latest.json', { cache: 'no-store' });
          if (!res.ok) throw new Error('models_http_' + res.status);
          return res;
        })
        .then(function (res) { return res.json(); })
        .then(draw)
        .catch(function () {
          root.innerHTML = '<p class="muted">Could not load the chart right now.</p>';
        });
    })();
"""


def model_chart_section(primary: dict) -> str:
    """Default axes are now DeepSWE pass@1 (Y) vs. its measured cost per
    task (X, log scale) - the only pairing on this page backed by a real
    measured cost (see config/models.yaml's frontier_metrics). A model
    DeepSWE has not measured gets a plain statement instead of a misleading
    chart - its Artificial Analysis scores still show up in
    model_scores_section below."""
    if primary.get("deepswe_pass_at_1") is None or primary.get("deepswe_cost_per_task_usd") is None:
        return (
            '<section class="md-section md-chart">'
            '<div class="md-rail">Cost vs. capability</div>'
            '<div class="md-prose"><p>This model has not been measured on DeepSWE (or any other '
            "benchmark with a real measured per-task cost) yet, so no cost/capability chart is "
            "drawn. Its Artificial Analysis benchmark scores are listed below.</p></div>"
            "</section>"
        )
    slug = escape(str(primary.get("url_slug") or ""))
    return (
        '<section class="md-section md-chart">'
        '<div class="md-rail">Cost vs. capability</div>'
        '<div class="md-prose">'
        f'<div id="modelChartRoot" class="md-chart-root" data-url-slug="{slug}">'
        '<p class="muted">Loading chart…</p></div>'
        "</div></section>"
    )


def model_deepswe_cost_table(primary: dict) -> str:
    """The model's DeepSWE result - the ONLY row on this page paired with a
    real, measured per-task cost (see the module's cost_basis machinery and
    config/models.yaml's frontier_metrics). A plain statement, never a
    fabricated row, when DeepSWE has not measured this model."""
    pass_at_1 = primary.get("deepswe_pass_at_1")
    if pass_at_1 is None:
        return (
            "<p>This model has not been measured on DeepSWE (or any other "
            "benchmark with a real measured per-task cost) yet.</p>"
        )
    cost = primary.get("deepswe_cost_per_task_usd")
    median_cost = primary.get("deepswe_median_cost_usd")
    n_runs = primary.get("deepswe_n_runs")
    ci_lo, ci_hi = primary.get("deepswe_ci_lo"), primary.get("deepswe_ci_hi")
    entry = model_metric_frontier(primary, "deepswe_pass_at_1")
    on = entry.get("on_frontier") if entry else None
    # When the model is on the frontier, report the variant that earned it
    # rather than whichever row `pick_primary_model` chose. The two heuristics disagreed, so /models and this page
    # published different costs beside the same claim. compute_frontier
    # records the qualifying run; the CI/run-count belong to `primary`'s own
    # row, so they are dropped when we switch to a different variant.
    qualifying_variant = (entry or {}).get("qualifying_variant")
    if on and (entry or {}).get("qualifying_metric_value") is not None:
        if qualifying_variant != primary.get("deepswe_effort"):
            pass_at_1 = entry.get("qualifying_metric_value")
            cost = entry.get("qualifying_cost")
            median_cost = None
            ci_lo = ci_hi = None
            n_runs = None
    frontier_html = (
        '<span class="badge">frontier</span>'
        if on is True
        else '<span class="muted">behind</span>'
        if on is False
        else '<span class="muted">-</span>'
    )
    detail_bits = []
    # Which configuration was actually measured. Effort swings measured cost
    # several-fold on one model (claude-opus-5: $11.84/task at max vs
    # $3.29 at medium), so a score shown without its effort reads as the
    # model's only behavior. Always disclosed when known.
    effort = qualifying_variant if on and qualifying_variant else primary.get("deepswe_effort")
    if effort:
        detail_bits.append(f"{effort} effort")
    if ci_lo is not None and ci_hi is not None:
        detail_bits.append(f"95% CI {fmt_fraction_pct(ci_lo)}-{fmt_fraction_pct(ci_hi)}")
    if n_runs is not None:
        detail_bits.append(f"{n_runs} runs")
    detail = f" ({', '.join(detail_bits)})" if detail_bits else ""
    median_html = (
        f' <span class="muted">(median {escape(fmt_task_cost(median_cost))})</span>'
        if median_cost is not None
        else ""
    )
    return (
        '<div class="mr-table-wrap"><table class="mr-table">'
        '<thead><tr><th scope="col">Benchmark</th><th scope="col">Pass@1</th>'
        '<th scope="col">Measured cost / task</th><th scope="col">Frontier</th></tr></thead>'
        "<tbody><tr>"
        f"<td>DeepSWE (agentic coding){escape(detail)}</td>"
        f'<td class="mr-num">{escape(fmt_fraction_pct(pass_at_1))}</td>'
        f'<td class="mr-num">{escape(fmt_task_cost(cost))}{median_html}</td>'
        f"<td>{frontier_html}</td>"
        "</tr></tbody></table></div>"
    )


def model_scores_section(primary: dict) -> str:
    """Measured DeepSWE task costs plus the AA intelligence index.

    The retired AA coding index is not rendered: AA froze that field on
    2026-09-11, so every model released afterwards would show a blank column
    (2026-10-24 decision log).

    Raw per-benchmark AA scores are deliberately NOT rendered. The v2 Free
    endpoint `pipeline/collect_models.py` reads omits them, so every row's
    `benchmarks` is `{}` and the row loop that used to read it could only ever
    add nothing. The legacy endpoint that still returns them retires
    2026-11-04 and was rejected as a bridge; if a tier that carries them is
    ever wired in, re-add the rows here next to `extract_aa_benchmarks`.
    """
    aa_rows: list[tuple[str, str]] = []
    value = primary.get("aa_intelligence_index")
    if value is not None:
        label = benchmark_label("aa_intelligence_index")
        if primary.get("variant_label"):
            label += f" ({variant_label_text(primary['variant_label']).lower()})"
        aa_rows.append((label, fmt_index_value(value)))

    if aa_rows:
        aa_body = "".join(
            f'<tr><td>{escape(label)}</td><td class="mr-num">{escape(value)}</td></tr>'
            for label, value in aa_rows
        )
        aa_html = (
            '<p class="md-cost-caveat">Artificial Analysis scores describe capability. '
            '<a href="/models/compare">Compare them against estimated token spend</a> '
            'with your cache mix; these estimates are not measured task costs.</p>'
            '<div class="mr-table-wrap"><table class="mr-table">'
            '<thead><tr><th scope="col">Benchmark</th><th scope="col">Score</th></tr></thead>'
            f"<tbody>{aa_body}</tbody></table></div>"
        )
    else:
        aa_html = "<p>No Artificial Analysis benchmark scores are tracked for this model yet.</p>"

    return (
        '<section class="md-section md-scores">'
        '<div class="md-rail">Benchmark scores</div>'
        '<div class="md-prose">'
        '<h3 class="md-subhead">Measured cost per task (DeepSWE)</h3>'
        f"{model_deepswe_cost_table(primary)}"
        '<h3 class="md-subhead">Artificial Analysis scores</h3>'
        f"{aa_html}"
        "</div></section>"
    )


def dedupe_variant_rows(group: list[dict], primary: dict) -> list[dict]:
    """One row per distinct variant label, keeping the most complete.

    A model's variant can appear twice when the two sources spell it
    differently enough not to join (LMArena "claude-opus-5-max" vs Artificial
    Analysis "Claude Opus 5 (Adaptive Reasoning, Max Effort)"), which rendered
    "Max effort" twice - once with scores and once entirely blank. Rank by how
    many of the displayed fields a row actually has so the surviving row is the
    informative one; the primary row always survives, since it is the one the
    rest of the page describes.
    """
    def completeness(row: dict) -> int:
        fields = ("aa_intelligence_index", "price_blended_per_1m", "arena_elo_coding")
        return sum(1 for f in fields if row.get(f) is not None)

    best: dict[str, dict] = {}
    for row in group:
        key = variant_label_text(row.get("variant_label"))
        current = best.get(key)
        if current is None or row is primary or (current is not primary and completeness(row) > completeness(current)):
            best[key] = row
    return list(best.values())


def model_variants_section(group: list[dict], primary: dict) -> str:
    group = dedupe_variant_rows(group, primary)
    if len(group) <= 1:
        return ""
    ordered = sorted(group, key=lambda r: (r is not primary, variant_label_text(r.get("variant_label"))))
    rows = []
    for m in ordered:
        label = variant_label_text(m.get("variant_label"))
        tag = ' <span class="muted">(shown above)</span>' if m is primary else ""
        rows.append(
            f"<tr><td>{escape(label)}{tag}</td>"
            f'<td class="mr-num">{escape(fmt_index_value(m.get("aa_intelligence_index")))}</td>'
            f'<td class="mr-num">{escape(fmt_model_price(m.get("price_blended_per_1m")))}</td></tr>'
        )
    n = len(group)
    return (
        '<section class="md-section md-variants">'
        '<div class="md-rail">Variants</div>'
        f'<div class="md-prose"><p>This page covers {n} reasoning-effort variants of the same model.</p>'
        '<div class="mr-table-wrap"><table class="mr-table">'
        '<thead><tr><th scope="col">Variant</th><th scope="col">AA intelligence index</th>'
        '<th scope="col">Blended /1M (3:1 input/output)</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></div></section>'
    )


def model_community_section(group: list[dict]) -> str:
    entries = [m for m in group if m.get("arena_elo_coding") is not None or m.get("arena_elo_overall") is not None]
    if not entries:
        return (
            '<section class="md-section md-community">'
            '<div class="md-rail">Community signal</div>'
            '<div class="md-prose"><p>No LMArena community rating is tracked for this model yet.</p></div>'
            "</section>"
        )
    show_variant_label = len(group) > 1
    rows = []
    for m in entries:
        label = variant_label_text(m.get("variant_label")) if show_variant_label else "Rating"
        rows.append(
            f"<tr><td>{escape(label)}</td>"
            f'<td class="mr-num">{escape(fmt_elo_value(m.get("arena_elo_coding")) or "-")}</td>'
            f'<td class="mr-num">{escape(fmt_elo_value(m.get("arena_elo_overall")) or "-")}</td>'
            f'<td class="mr-num">{escape(fmt_votes_value(m.get("arena_votes")) or "-")}</td></tr>'
        )
    return (
        '<section class="md-section md-community">'
        '<div class="md-rail">Community signal</div>'
        '<div class="md-prose">'
        '<div class="mr-table-wrap"><table class="mr-table">'
        '<thead><tr><th scope="col">Variant</th><th scope="col">Coding Elo</th>'
        '<th scope="col">Overall Elo</th><th scope="col">Votes</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div></div></section>'
    )


def model_sources_section(sources: dict, group: list[dict]) -> str:
    """Render provenance for the sources that supplied this model's facts."""
    has_aa = any(m.get("aa_intelligence_index") is not None for m in group)
    has_elo = any(m.get("arena_elo_coding") is not None or m.get("arena_elo_overall") is not None for m in group)
    has_deepswe = any(m.get("deepswe_pass_at_1") is not None for m in group)
    has_first_party = any("first_party" in (m.get("joined_sources") or []) for m in group)
    if not has_aa and not has_elo and not has_deepswe and not has_first_party:
        return ""
    lmarena = sources.get("lmarena") or {} if isinstance(sources, dict) else {}
    aa = sources.get("artificial_analysis") or {} if isinstance(sources, dict) else {}
    deepswe = sources.get("deepswe") or {} if isinstance(sources, dict) else {}
    first_party = sources.get("first_party") or {} if isinstance(sources, dict) else {}
    items = []
    if has_elo:
        url = safe_http_url(lmarena.get("url"))
        label = squeeze(lmarena.get("attribution")) or "LMArena"
        link = f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>' if url != "#" else escape(label)
        items.append(f"<li>{link} - Elo rankings are crowd preference votes, not a benchmark score.</li>")
    if has_aa:
        url = safe_http_url(aa.get("url"))
        label = squeeze(aa.get("attribution")) or "Artificial Analysis"
        link = f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>' if url != "#" else escape(label)
        note = "" if aa.get("available") else ' <span class="muted">- not connected on this deployment.</span>'
        items.append(f"<li>{link}{note}</li>")
    if has_deepswe:
        url = safe_http_url(deepswe.get("url"))
        label = squeeze(deepswe.get("attribution")) or "DeepSWE / Datacurve"
        link = f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>' if url != "#" else escape(label)
        items.append(f"<li>{link} - the only measured (not per-token-estimated) cost per task in this catalog.</li>")
    if has_first_party:
        url = safe_http_url(first_party.get("url"))
        label = squeeze(first_party.get("attribution")) or "First-party model announcements"
        link = f'<a href="{escape(url)}" target="_blank" rel="noopener">{escape(label)}</a>' if url != "#" else escape(label)
        official = next((safe_http_url(m.get("official_url")) for m in group if safe_http_url(m.get("official_url")) != "#"), "#")
        official_link = f' <a href="{escape(official)}" target="_blank" rel="noopener">Read the announcement.</a>' if official != "#" else ""
        items.append(f"<li>{link} - launch identity and date from the originating lab.{official_link}</li>")
    return f'<aside class="md-sources"><h2>Sources and attribution</h2><ul>{"".join(items)}</ul></aside>'


def assumes_write_rate(rates: dict) -> bool:
    """Same rule as `assumesWriteRate` in web/model-comparison.mjs."""
    return (
        rates.get("cache_read") is not None
        and rates.get("cache_write") is None
        and rates.get("cache_write_1h") is None
    )


def model_pricing_section(primary: dict) -> str:
    offer = primary.get("pricing")
    if not offer:
        body = "<p>No matched provider pricing is available yet.</p>"
    else:
        rates = offer["rates"]
        fields = [("Input", "input"), ("Output", "output"), ("Cache read", "cache_read"),
                  (f"Cache write ({offer.get('write_ttl') or 'default'})", "cache_write"),
                  ("Cache write (1 hour)", "cache_write_1h")]
        cells = []
        for label, key in fields:
            value = rates.get(key)
            text = "Unknown" if value is None else f"${value:,.6f}".rstrip("0").rstrip(".")
            if key.startswith("cache_write") and value is not None and offer["write_basis"] != "replacement":
                text = "Unverified basis"
            if key == "cache_write" and assumes_write_rate(rates):
                text = f"Not listed. Estimates assume the input rate, ${rates['input']:,.6f}".rstrip("0").rstrip(".")
            cells.append(f'<tr><th scope="row">{escape(label)}</th><td>{escape(text)}</td></tr>')
        stale = " Last successful snapshot is over 24 hours old; excluded from estimates." if offer.get("stale") else ""
        tiers = " Long-context tiers apply; use the comparison page for a prompt length estimate." if offer.get("tiers") else ""
        body = (
            f'<p>USD per million tokens via <a href="{escape(safe_http_url(offer["source_url"]))}">OpenRouter</a>, '
            f'{escape(offer["provider"])} ({escape(offer["tag"])}). Checked {escape(offer["checked_at"][:16].replace("T", " "))} UTC.{stale}</p>'
            '<table class="mr-table"><thead><tr><th scope="col">Token type</th><th scope="col">USD /1M</th></tr></thead>'
            f'<tbody>{"".join(cells)}</tbody></table>'
            f'<p>Cache-write rates with a verified basis replace the ordinary input charge. Unknown rates are never treated as zero.{tiers}</p>'
        )
    return ('<section class="md-section md-pricing"><div class="md-rail">Token prices</div>'
            f'<div class="md-prose">{body}<p><a href="/models/compare">Compare cost and intelligence →</a></p></div></section>')


def model_body(
    group: list[dict],
    primary: dict,
    primary_by_slug: dict[str, dict],
    sources: dict,
) -> str:
    parts = [
        model_pricing_section(primary),
        model_frontier_section(primary, primary_by_slug),
        model_chart_section(primary),
        model_scores_section(primary),
        model_variants_section(group, primary),
        model_community_section(group),
        model_sources_section(sources, group),
    ]
    return "\n".join(p for p in parts if p)


MODEL_DETAIL_CSS = """\
    body { font-family:var(--font-sans); }
    main { max-width:980px; padding-left:1.35rem; padding-right:1.35rem; }
    #meta { font-family:var(--font-mono); font-size:.8125rem; letter-spacing:.03em; }

    .md-hero { margin:2.3rem 0 1.7rem; }
    .md-kicker { margin:0 0 .55rem; font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--accent); }
    .md-headline { margin:0; max-width:28ch; font-family:var(--font-display);
      font-weight:650; letter-spacing:calc(-.025em * var(--tight, 1)); line-height:max(1.12, var(--lead-floor, 0)); font-size:var(--title-size); }
    .md-readout { margin:1rem 0 0; font-family:var(--font-mono);
      font-size:.8125rem; letter-spacing:.03em; color:var(--muted); }
    .md-readout .sep { color:var(--separator); margin:0 .45rem; }
    .md-official { margin:.85rem 0 0; }
    .md-official a { font-weight:600; text-decoration:none; }
    .md-official a:hover { text-decoration:underline; }

    .md-section { display:grid; grid-template-columns:minmax(10rem,.32fr) minmax(0,1.68fr);
      gap:.4rem 2.2rem; padding:1.6rem 0; border-bottom:1px solid var(--border); }
    .md-section:first-of-type { border-top:1px solid var(--border); margin-top:1.8rem; }
    .md-rail { font-family:var(--font-mono); font-size: .8125rem; font-weight:700;
      letter-spacing: 0; text-transform: none; color:var(--label); line-height:calc(1.4 + var(--lead, 0)); }
    .md-prose { min-width:0; max-width:48rem; }
    .md-prose p { margin:0 0 .9rem; font-size:1rem; line-height:calc(1.6 + var(--lead, 0)); }
    .md-prose p:last-child { margin-bottom:0; }
    .md-cost-caveat { color:var(--muted); font-size:.9375rem !important; }
    .md-subhead { margin:1.5rem 0 .6rem; font-size:1rem; font-weight:700; }
    .md-subhead:first-child { margin-top:0; }

    .md-frontier-list { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.8rem; }
    .md-frontier-item { font-size:1rem; line-height:calc(1.55 + var(--lead, 0)); }
    .badge-off { color:var(--muted); border-color:var(--border); background:transparent; }

    .md-chart-caption { font-size:.875rem; margin:0 0 .6rem; }
    .md-chart-root .state, .md-chart-root p { color:var(--muted); }
    .mr-chart-wrap { margin:0; overflow-x:auto; border:1px solid var(--border); background:var(--card); }
    .mr-chart-wrap svg { display:block; min-width:480px; width:100%; height:auto; }
    .mr-axis-line { stroke:var(--border); stroke-width:1; }
    .mr-frontier-path { fill:none; stroke:var(--accent); stroke-width:1.25; opacity:.55; }
    .md-point { cursor:pointer; }
    .md-point:focus-visible { outline:3px solid color-mix(in srgb, var(--accent) 55%, transparent); outline-offset:2px; }

    .mr-table-wrap { margin:.9rem 0 0; overflow-x:auto; border:1px solid var(--border); }
    table.mr-table { width:100%; border-collapse:collapse; font-size:.9375rem; }
    table.mr-table th, table.mr-table td { padding:.55rem .75rem; text-align:left; border-bottom:1px solid var(--border); }
    table.mr-table thead th { background:var(--apply-wash); font-family:var(--font-mono);
      font-size: .8125rem; font-weight:700; letter-spacing: 0; text-transform: none; color:var(--muted);
      white-space:nowrap; }
    table.mr-table tbody tr:last-child td { border-bottom:0; }
    table.mr-table tbody tr:hover { background:var(--apply-wash); }
    table.mr-table td.mr-num { font-variant-numeric:tabular-nums; text-align:right; white-space:nowrap; }

    .md-sources { margin:2rem 0 0; padding:.9rem 1rem; border:1px solid var(--border); background:var(--card); }
    .md-sources h2 { margin:0 0 .5rem; font-size:.9375rem; font-family:var(--font-mono);
      letter-spacing: 0; text-transform: none; color:var(--muted); }
    .md-sources ul { margin:0; padding:0; list-style:none; display:flex; flex-direction:column; gap:.5rem; }
    .md-sources li { font-size:.875rem; line-height:calc(1.5 + var(--lead, 0)); }
    .md-sources a { text-decoration:none; font-weight:600; }
    .md-sources a:hover { text-decoration:underline; }

    button:focus-visible, a:focus-visible, select:focus-visible {
      outline:3px solid color-mix(in srgb,var(--accent) 50%,transparent); outline-offset:3px; }
    @media (max-width:620px) {
      main { padding-left:1rem; padding-right:1rem; }
      .md-section { grid-template-columns:1fr; gap:.5rem; }
    }
    @media (prefers-reduced-motion:reduce) { * { scroll-behavior:auto !important; } }
"""


def load_models_artifact() -> dict:
    data = load_json(MODELS_DIR / "latest.json")
    if not isinstance(data, dict):
        return {"generated_at": None, "sources": {}, "models": []}
    data.setdefault("sources", {})
    data.setdefault("models", [])
    from collect_models import load_config
    from model_pricing import apply_pricing, read_prices
    artifact = apply_pricing(data, read_prices(MODELS_DIR / "pricing.json"), load_config())
    mark_primary_models(artifact["models"])
    whats_new.mark_models(artifact, whats_new.load_windows()["model_days"])
    return artifact


def write_models_static_json(artifact: dict) -> int:
    """Emit the Model Release Radar catalog as a STATIC file, not an API.

    Vercel's Hobby plan caps a deployment at 12 serverless functions and the
    project was already at 12, so `api/models.js` made every deploy fail. That
    function only ever read a committed JSON file and filtered/sorted it -
    work the pages already redo client-side - so there is nothing to run at
    request time. Top-level non-HTML files under web/ are copied to the public
    root by scripts/build_site.py, so this is served at /models-data.json.
    """
    payload = {
        "generated_at": artifact.get("generated_at"),
        "sources": artifact.get("sources") or {},
        "agent_mix": artifact.get("agent_mix"),
        "models": artifact.get("models") or [],
    }
    full_path = WEB_DIR / "models-data.json"
    full_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return full_path.stat().st_size


def model_description(primary: dict, title: str, org: str) -> str:
    """The figures people search a model for, each only while it is known."""
    offer = primary.get("pricing") or {}
    facts = []
    if primary.get("price_input_per_1m") is not None and primary.get("price_output_per_1m") is not None:
        costs = (fmt_model_price(primary[k]).removesuffix("/1M") for k in ("price_input_per_1m", "price_output_per_1m"))
        facts.append("{} input and {} output per 1M tokens".format(*costs))
    if offer.get("context_length"):
        facts.append(f"{page_seeds.tokens(offer['context_length'])} context")
    if primary.get("aa_intelligence_index") is not None:
        facts.append(f"intelligence index {fmt_index_value(primary['aa_intelligence_index'])}")
    lead = f"{title} by {org}" if org else title
    return clip(f"{lead}: {', '.join(facts) or 'price and scores pending'}. Compare its cost and benchmarks with every other tracked model.", 250)


def render_model_pages(base_url: str, artifact: dict) -> list[tuple[str, str | None]]:
    """Render web/models/<url_slug>.html for every distinct base model in
    data/models/latest.json; return sitemap entries. Stale pages for models
    that dropped out of the artifact are pruned, same as story/topic pages."""
    models = artifact.get("models") or []
    sources = artifact.get("sources") or {}
    lastmod = (iso_or_none(artifact.get("generated_at")) or "")[:10] or None

    groups = group_models_by_url_slug(models)
    primary_by_slug = {slug: pick_primary_model(group) for slug, group in groups.items()}

    out_dir = WEB_DIR / "models"
    sitemap_entries: list[tuple[str, str | None]] = []
    written: set[str] = set()

    for slug, group in groups.items():
        primary = primary_by_slug[slug]
        title = squeeze(primary.get("display_name")) or squeeze(primary.get("name")) or slug
        org = squeeze(primary.get("organization"))
        description = model_description(primary, title, org)
        canonical = f"{base_url}/models/{slug}"
        published = iso_or_none(primary.get("release_date"))
        html = render_page(
            title=title if "price and scores pending" in description else f"{title}: API pricing, context window and benchmarks",
            description=description,
            canonical=canonical,
            published=published,
            h1="Models",
            meta_line="Price/capability frontier position, benchmark scores, and community signal",
            json_href="/models-data.json",
            archive="",
            recap_title=title,
            recap_range="",
            title_html=model_hero(primary),
            intro_html="<!-- intro is inside the model hero -->",
            body_html=model_body(group, primary, primary_by_slug, sources),
            extra_css=MODEL_DETAIL_CSS,
            extra_js=MODEL_CHART_JS,
            json_ld=[
                article_node(
                    type_="Article",
                    title=title,
                    description=description,
                    canonical=canonical,
                    published=published,
                    base_url=base_url,
                ),
                breadcrumb_node(
                    base_url,
                    [("Home", "/"), ("Models", "/models"), (title, f"/models/{slug}")],
                ),
            ],
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"{slug}.html").write_text(html, encoding="utf-8")
        written.add(f"{slug}.html")
        sitemap_entries.append((slug, lastmod))

    prune_orphans(out_dir, SLUG_HTML_RE, written)
    sitemap_entries.sort(key=lambda t: t[0])
    return sitemap_entries


FEED_SEED_START = render_home.FEED_SEED_START
FEED_SEED_END = render_home.FEED_SEED_END
FEED_SEED_MAX_ITEMS = 12
FEED_SEED_MIN_ITEMS = 6


def select_seed_window(entries: list[tuple[date | None, dict]]) -> list[tuple[date | None, dict]]:
    """Narrowest recent date window that still fills the seed.

    The feed JS defaults to Today and widens when that window comes back thin;
    the crawler-visible seed applies the same rule so both describe the same
    period instead of the seed silently spanning a week. ``entries`` arrives in
    ranked order and that order is preserved.
    """
    days = sorted({d for d, _ in entries if d is not None}, reverse=True)
    for cutoff in days:
        window = [e for e in entries if e[0] is not None and e[0] >= cutoff]
        if len(window) >= FEED_SEED_MIN_ITEMS:
            return window[:FEED_SEED_MAX_ITEMS]
    return entries[:FEED_SEED_MAX_ITEMS]


def _feed_seed_block(story_sids: set[str], code: str = locales.DEFAULT) -> tuple[str, int] | None:
    """The home page's crawler-visible feed snapshot, markers included.

    The home page is client-rendered, so crawlers, link unfurlers, and no-JS
    readers would see an empty shell. This builds the top items from the
    committed feed snapshot (data/processed/latest.json) as the marker region
    inside <section id="list">; the feed JS overwrites the region on boot, so
    readers with JS never diverge from the live feed. ``None`` when there is
    nothing to show.

    ``code`` is the page's language. Its chrome (heading, links, closing
    note) is that language's text, and links go to localized pages that
    exist. The items come from the English snapshot, so another language
    marks them ``lang="en"``.
    """
    ui = locales.ui(code)
    en_attr = "" if code == locales.DEFAULT else ' lang="en"'
    items = load_json(ROOT / "data" / "processed" / "latest.json")
    if not isinstance(items, list):
        return None

    def score(it: dict) -> float:
        try:
            return float(it.get("final_score") or 0)
        except (TypeError, ValueError):
            return 0.0

    ranked = sorted(
        (i for i in items if isinstance(i, dict) and i.get("title")),
        key=score,
        reverse=True,
    )
    eligible: list[tuple[date | None, dict]] = []
    for it in ranked:
        if safe_http_url(it.get("url")) == "#":
            continue
        published = parse_dt(it.get("published"))
        eligible.append((published.date() if published else None, it))

    # Brief-lens parity: the live feed's default Brief excludes every release
    # item (api/feed.js isBriefExcludedReleaseItem), so the crawler-visible
    # seed hides them too. The release tier orders Releases, not Brief.
    # Starvation guard: when the filtered list can no longer fill the seed,
    # fall back to the unfiltered list; the resulting ordering divergence from
    # the blended live feed is accepted over showing an empty seed.
    brief_eligible = [e for e in eligible if not _is_brief_excluded_release_item(e[1])]
    if len(brief_eligible) >= FEED_SEED_MIN_ITEMS:
        eligible = brief_eligible

    cards = []
    seeded_dates = []
    seeded_stamps: list[datetime] = []
    for published_date, it in select_seed_window(eligible):
        url = safe_http_url(it.get("url"))
        title = _trim_title_suffix(
            _strip_html_tags(str(it.get("title"))),
            str(it.get("source") or ""),
            url,
        )
        summary = _strip_html_tags(str(it.get("summary_1line") or it.get("summary") or ""))
        if _echoes_title(title, summary):
            summary = ""  # echoing the headline reads as duplication
        if _looks_like_keyword_list(summary):
            summary = ""
        summary = _clean_release_summary(summary, str(it.get("type") or "news"))
        # Historical google-news excerpts repeat the syndicated headline,
        # often followed by the bare publisher name with no separator
        # ("... From Today Bloomberg.com"); anything left after removing
        # the echoed headline is publisher debris.
        if summary and _NEWS_GOOGLE_HOST_RE.match(urlparse(url).hostname or ""):
            low_title = title.lower()
            if low_title and summary.lower().startswith(low_title):
                rest = summary[len(title):].strip()
                rest = re.sub(r"^(?:[-\u2013|]\s*)+", "", rest)
                if _GNEWS_SITE_TAIL_RE.match(rest.split()[-1] if rest.split() else ""):
                    rest = ""
                summary = rest
            else:
                for sep in (" - ", " | "):
                    idx = summary.rfind(sep)
                    if idx <= 0:
                        continue
                    tail = summary[idx + len(sep):].strip()
                    if tail and len(tail.split()) <= 3 and _GNEWS_SITE_TAIL_RE.match(tail):
                        summary = summary[:idx].strip()
                        break
            if len(summary) < 25:
                summary = ""
        summary = summary.strip()
        is_release_row = str(it.get("type") or "") == "release" and (
            not summary or _GENERIC_RELEASE_NOTES_RE.search(summary)
        )
        shown_summary = "" if is_release_row else summary
        sid = story_sid(url)
        has_story = sid in story_sids
        story_href = render_home.localize(code, f"/story/{sid}")
        perma = f' <a href="{story_href}">{escape(ui["seed.context"], quote=False)}</a>' if has_story else ""
        ranked_why = "" if (is_release_row or story_why(it)) else _ranked_because(it, code)
        meta = " · ".join(
            x
            for x in (
                seed_source_label(it, url),
                published_date.isoformat() if published_date else "",
                ranked_why,
            )
            if x
        )
        meta_context = ""
        if not shown_summary and has_story:
            context_link = f'<a href="{story_href}">{escape(ui["seed.contextShort"], quote=False)}</a>'
            meta_context = f" · {context_link}" if meta else context_link
            perma = ""
        summary_html = escape(clip(shown_summary, 240))
        if summary_html and en_attr:
            summary_html = f"<span{en_attr}>{summary_html}</span>"
        body = f"<p>{summary_html}{perma}</p>" if shown_summary or perma else ""
        cards.append(
            '<article class="seed-item'
            + (' release-row">' if is_release_row else '">')
            + f'<p class="seed-meta">{escape(meta)}{meta_context}</p>'
            + f'<h3><a href="{escape(url)}" rel="noopener"{en_attr}>{escape(title)}</a></h3>'
            + f"{body}</article>"
        )
        seeded_dates.append(published_date)
        stamps = (parse_dt(it.get(k)) for k in ("collected_at", "last_seen", "published"))
        seeded_stamps.extend(s for s in stamps if s is not None)
    if not cards:
        return None
    heading = _seed_heading(
        sorted(d for d in seeded_dates if d is not None),
        max(seeded_stamps) if seeded_stamps else None,
        code,
    )
    caught_up = escape(ui["end.caughtAll"], quote=False)
    summary_note = escape(ui["seed.summary"].format(count=len(cards)), quote=False)
    recap_link = escape(ui["seed.recap"], quote=False)
    recap_href = render_home.localize(code, "/daily")
    block = (
        f"{FEED_SEED_START}\n"
        "      <!-- Generated by pipeline/render_static_pages.py from data/processed/latest.json.\n"
        "           Crawler/no-JS-visible snapshot of the latest 24-item edition (release\n"
        "           items excluded). The live default 24h Brief is the admission ledger;\n"
        "           the feed JS replaces this region on boot. Do not hand-edit between\n"
        "           these markers. -->\n"
        '      <div class="feed-seed">\n'
        f"        <h2>{heading}</h2>\n        "
        + "\n        ".join(cards)
        + f'\n        <div class="end-marker" role="status">\n'
          f'          <div class="end-marker-title">✓ {caught_up}</div>\n'
          f'          <div class="end-marker-sub">{summary_note}</div>\n'
          "        </div>\n"
        f'\n        <p class="seed-more"><a href="{recap_href}">{recap_link}</a></p>\n'
        "      </div>\n"
        f"      {FEED_SEED_END}"
    )
    return block, len(cards)


def seed_feed_shell(base_url: str, story_sids: set[str], models: dict | None = None, skills: dict | None = None) -> int:
    """Regenerate the pages of ``render_home`` with their data spliced in: the feed
    snapshot and home sections, the line that counts what is new in ``models``
    and ``skills``, the Playbook, and from ``models`` and the
    storylines index the pages their scripts draw (``page_seeds``).

    Writes ``web/home-sections*.json`` first; it runs after every other page
    is rendered, so a section links only localized pages that exist. Idempotent:
    a file is only rewritten when its content changed. Returns the number of
    seeded cards (0 keeps the snapshot each page already carries).
    """
    seeds = {code: _feed_seed_block(story_sids, code) for code in locales.LOCALES}
    sections = home_sections.write()
    new = whats_new.counts(models or {}, skills or {})
    drawn = page_seeds.build(ROOT / "data", models or {}, load_json(STORYLINES_DIR / "index.json"))
    render_home.write_pages({
        code: {
            "whats-new": whats_new.seed_block(new, code),
            "sections": home_sections.seed_block(sections[code], code),
            **({"feed": seeds[code][0]} if seeds[code] else {}),
            **drawn.get(code, {}),
        }
        for code in locales.LOCALES
    })
    default_seed = seeds[locales.DEFAULT]
    return default_seed[1] if default_seed else 0


def prune_orphans(out_dir: Path, html_re: re.Pattern, keep: set[str]) -> None:
    if not out_dir.is_dir():
        return
    for path in out_dir.glob("*.html"):
        if html_re.match(path.name) and path.name not in keep:
            path.unlink()
            # Log a repo-relative path when the output lives under ROOT (the
            # production case) and the absolute one otherwise, so a caller
            # rendering into a temp dir logs instead of raising ValueError.
            try:
                shown = path.relative_to(ROOT)
            except ValueError:
                shown = path
            print(f"pruned stale page: {shown}")


def week_end_date(week_id: str) -> str | None:
    """End (Sunday) of an ISO week id 'YYYY-Www', for sitemap lastmod."""
    m = re.match(r"^(\d{4})-W(\d{2})$", str(week_id))
    if not m:
        return None
    try:
        return date.fromisocalendar(int(m.group(1)), int(m.group(2)), 7).isoformat()
    except ValueError:
        return None


def i18n_source_for_path(source_path: str, stories: dict[str, dict], storylines: dict[str, dict], wiki: dict, foundations: dict) -> dict | None:
    """Return the English source object whose hash gates a translation artifact."""
    path = str(source_path or "").strip()
    if not path.startswith("/"):
        return None
    parts = [p for p in path.split("/") if p]
    if len(parts) != 2:
        return None
    surface, ident = parts
    if surface == "daily" and DATE_FILE_RE.match(f"{ident}.json"):
        return load_json(DAILY_DIR / f"{ident}.json")
    if surface == "weekly" and WEEK_FILE_RE.match(f"{ident}.json"):
        return load_json(WEEKLY_DIR / f"{ident}.json")
    if surface == "playbook" and DATE_FILE_RE.match(f"{ident}.json"):
        return load_json(PLAYBOOK_DIR / f"{ident}.json")
    if surface == "story" and SID_HTML_RE.match(f"{ident}.html"):
        return stories.get(ident)
    if surface == "storyline" and SLUG_RE.match(ident):
        return storylines.get(ident)
    if surface == "topic" and SLUG_RE.match(ident):
        return (wiki.get("nodes") or {}).get(ident)
    if surface == "foundations" and SLUG_RE.match(ident):
        return (foundations.get("concepts") or {}).get(ident)
    return None


# Top-level fields attached to an English source after it is published, which
# do not change any text a translation carries. The daily/weekly video routines
# add ``video`` to a recap after its Korean version is written; hashing it would
# mark that translation stale before the 08:00 KST email.
I18N_VOLATILE_KEYS = ("video",)


def _i18n_hash_payload(source: dict) -> str:
    payload = json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def i18n_source_hash(source: dict) -> str:
    """Hash a translation artifact records for its English source."""
    if isinstance(source, dict) and any(k in source for k in I18N_VOLATILE_KEYS):
        source = {k: v for k, v in source.items() if k not in I18N_VOLATILE_KEYS}
    return _i18n_hash_payload(source)


def i18n_hash_matches(artifact_hash: str, source: dict) -> bool:
    """True when an artifact hash is fresh for ``source``.

    Accepts the current hash and the legacy full-object hash, so artifacts
    written before ``I18N_VOLATILE_KEYS`` existed stay fresh.
    """
    value = str(artifact_hash or "")
    return bool(value) and value in {i18n_source_hash(source), _i18n_hash_payload(source)}


def superseded_storyline_slugs(storyline_details: list[dict], index: dict | None = None) -> set[str]:
    """Slugs whose English page is not the thread: a redirect to a live one, or withdrawn."""
    if index is None:
        index = load_json(STORYLINES_DIR / "index.json") or {}
    active_members = {
        str(s.get("slug")): {str(x) for x in (s.get("member_sids") or [])}
        for s in (index.get("storylines") or [])
        if isinstance(s, dict) and s.get("slug")
    }
    rejected = storyline_slugs_where(is_rejected)
    return {
        str(sl.get("slug"))
        for sl in storyline_details
        if isinstance(sl, dict)
        and sl.get("slug")
        and str(sl.get("slug")) not in active_members
        and (str(sl.get("slug")) in rejected or _redirect_target(sl, active_members))
    }


# Localized data an API serves into a client shell (`/ko/` overlays
# feed/cards.json onto /api/feed and updates/titles.json onto /api/updates,
# `/ko/playbook` reads playbook/*.json through /api/playbook). It has no English
# static page to localize, so the static renderer leaves it alone. The `/ko/`
# home page itself is rendered by render_home.py and listed in the sitemap next
# to `/`.
# Data folders under data/i18n/<locale>/ that are not translated pages: served
# through the API (latest = the newest recap per kind), or (briefs) read by the
# renderer as data.
I18N_API_SERVED_SURFACES = ("briefs", "feed", "latest", "playbook", "updates")


def collect_i18n_pages(
    stories: dict[str, dict],
    storyline_details: list[dict],
    wiki: dict,
    foundations: dict,
    superseded_storylines: set[str] | None = None,
) -> dict[str, list[dict]]:
    """Return fresh pre-translated artifacts grouped by English source path.

    A storyline merged into another thread or rejected by the editor no longer
    shows its stories, so its translation is not published even when its source
    hash is still fresh.
    """
    if superseded_storylines is None:
        superseded_storylines = superseded_storyline_slugs(storyline_details)
    storylines = {
        str(item.get("slug")): item
        for item in storyline_details
        if isinstance(item, dict) and item.get("slug")
        and str(item.get("slug")) not in superseded_storylines
    }
    grouped: dict[str, list[dict]] = {}
    if not I18N_DIR.is_dir():
        return grouped
    for locale_dir in sorted(p for p in I18N_DIR.iterdir() if p.is_dir()):
        locale = locale_dir.name
        for artifact_path in sorted(locale_dir.glob("**/*.json")):
            if artifact_path.name == "manifest.json":
                continue
            try:
                rel_parts = artifact_path.relative_to(locale_dir).parts
            except ValueError:
                rel_parts = ()
            if rel_parts and rel_parts[0] in I18N_API_SERVED_SURFACES:
                continue
            artifact = load_json(artifact_path)
            if not isinstance(artifact, dict):
                continue
            source_path = str(artifact.get("source_path") or "")
            source = i18n_source_for_path(source_path, stories, storylines, wiki, foundations)
            if not source:
                print(f"warning: i18n source missing path={source_path}", file=sys.stderr)
                continue
            if not i18n_hash_matches(artifact.get("source_hash"), source):
                print(f"warning: i18n source_hash stale path={source_path}", file=sys.stderr)
                continue
            page = {
                "locale": locale,
                "language_label": locales.get(locale).label if locale in locales.LOCALES else locale,
                "source_path": source_path,
                "canonical_path": f"/{locale}{source_path}",
                "translated_at": str(artifact.get("translated_at") or ""),
                "artifact": artifact,
                "source": source,
            }
            grouped.setdefault(source_path, []).append(page)
    return grouped


def html_attr_replace(html: str, pattern: str, value: str) -> str:
    return re.sub(pattern, lambda m: f"{m.group(1)}{escape(value)}{m.group(2)}", html, count=1)


def i18n_alternates(base_url: str, page: dict) -> list[tuple[str, str]]:
    english_url = f"{base_url}{page['source_path']}"
    return [
        (str(page["locale"]), f"{base_url}{page['canonical_path']}"),
        ("en", english_url),
        *((code, f"{base_url}{path}") for code, path, _ in page.get("siblings", [])),
        ("x-default", english_url),
    ]


def render_i18n_alternate_links(base_url: str, page: dict) -> str:
    return "\n".join(
        f'  <link rel="alternate" hreflang="{escape(code)}" href="{escape(url)}" />'
        for code, url in i18n_alternates(base_url, page)
    )


def i18n_language_links(page: dict) -> list[tuple[str, str, str]]:
    """A translated page's links: the English page, then every other
    translation of the same page."""
    english = (locales.DEFAULT, str(page["source_path"]), locales.get(locales.DEFAULT).label)
    return [english, *page.get("siblings", [])]


def render_i18n_language_action(page: dict) -> str:
    return " ".join(render_home.language_link(*link) for link in i18n_language_links(page))


def localized_og_rel(
    source_path: str,
    locale: str,
    *,
    title: str,
    stats: str = "",
    dateline: str = "",
    dek: str = "",
) -> str:
    parts = [p for p in source_path.strip("/").split("/") if p]
    if len(parts) < 2 or not title:
        return ""
    kind, ident = parts[0], parts[1]
    if kind not in {"daily", "weekly", "story", "storyline", "topic", "foundations"}:
        return ""
    label = locales.get(locale).label
    kicker = f"{label} " + {
        "daily": "daily brief",
        "weekly": "weekly recap",
        "story": "story brief",
        "storyline": "AI storyline",
        "topic": "agent know-how",
        "foundations": "foundations",
    }.get(kind, "edition")
    return og_cards.ensure(
        kind,
        ident,
        kicker=kicker,
        title=title,
        stats=stats or f"{label} edition",
        dateline=dateline,
        dek=dek,
        locale=locale,
    )


def clean_generated_i18n_html(html: str) -> str:
    return re.sub(r"(?m)^[ \t]+$", "", html)


def localized_recap_overlay(source: dict, artifact: dict) -> dict:
    recap = copy.deepcopy(source)
    for key in ("title", "intro", "highlights"):
        value = artifact.get(key)
        if value:
            recap[key] = value
    if not recap.get("highlights") and artifact.get("bullets"):
        recap["highlights"] = artifact["bullets"]

    translated_categories = artifact.get("categories")
    if not isinstance(translated_categories, list):
        return recap
    categories = recap.get("categories") if isinstance(recap.get("categories"), list) else []
    for idx, category in enumerate(categories):
        if idx >= len(translated_categories) or not isinstance(category, dict):
            continue
        translated_category = translated_categories[idx]
        if not isinstance(translated_category, dict):
            continue
        for key in ("name", "summary"):
            if translated_category.get(key):
                category[key] = translated_category[key]
        translated_articles = translated_category.get("articles")
        articles = category.get("articles") if isinstance(category.get("articles"), list) else []
        if not isinstance(translated_articles, list):
            continue
        for article_idx, article in enumerate(articles):
            if article_idx >= len(translated_articles) or not isinstance(article, dict):
                continue
            translated_article = translated_articles[article_idx]
            if not isinstance(translated_article, dict):
                continue
            for key in ("title", "summary", "do_this"):
                if translated_article.get(key):
                    article[key] = translated_article[key]
    return recap


def localized_archive_options(kind: str, locale: str) -> list[tuple[str, str]]:
    """Archive picker rows for a localized recap page: the localized page and
    title when a fresh translation exists, the English page otherwise."""
    spec = {"daily": (DAILY_DIR, DATE_FILE_RE, "date"), "weekly": (WEEKLY_DIR, WEEK_FILE_RE, "week")}[kind]
    rows = []
    for r in load_recaps(*spec):
        ident = str(r[spec[2]])
        artifact = load_json(I18N_DIR / locale / kind / f"{ident}.json")
        if isinstance(artifact, dict) and i18n_hash_matches(artifact.get("source_hash"), r):
            rows.append((f"/{locale}/{kind}/{ident}", f"{ident} · {squeeze(artifact.get('title'))}"))
        else:
            rows.append((f"/{kind}/{ident}", f"{ident} · {squeeze(r.get('title'))}"))
    return rows


def render_i18n_daily_page(
    base_url: str,
    page: dict,
    story_sids: set[str] | None = None,
    playbook_index: dict[str, dict] | None = None,
) -> str | None:
    source_path = str(page["source_path"])
    ident = source_path.rsplit("/", 1)[-1]
    source = load_json(DAILY_DIR / f"{ident}.json")
    if not isinstance(source, dict):
        print(f"warning: i18n daily source missing path={source_path}", file=sys.stderr)
        return None

    artifact = page["artifact"]
    recap = localized_recap_overlay(source, artifact)
    day = str(recap["date"])
    locale = str(page["locale"])
    canonical_path = str(page["canonical_path"])
    canonical = f"{base_url}{canonical_path}"
    english_url = f"{base_url}{source_path}"
    cats = recap.get("categories") or []
    total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
    title = squeeze(recap.get("title")) or f"Daily recap — {day}"
    description = clip(squeeze(artifact.get("description")) or recap_description(recap), 250)
    published = iso_or_none(recap.get("generated_at"))
    copy = recap_copy(locale)
    archive_options = localized_archive_options("daily", locale)
    og_rel = localized_og_rel(
        source_path,
        locale,
        title=title,
        stats=f"{total} articles · {len(cats)} categories",
        dateline=fmt_long_date(day),
        dek=og_dek(recap),
    )
    og_image = f"{base_url}{og_rel}" if og_rel else ""
    html = render_page(
        title=title,
        description=description,
        canonical=canonical,
        published=published,
        h1=copy["h1_daily"],
        meta_line=meta_line_for(recap, locale),
        json_href=f"/api/daily?date={day}",
        archive=render_archive_select(archive_options, f"/{locale}/daily/{day}", copy["archive_day"]),
        recap_title=title,
        recap_range="",
        title_html=daily_hero(recap, locale),
        intro_html=render_intro(recap, copy["tldr_daily"]) + daily_top_cta_html(recap, locale),
        body_html=render_video(recap, "daily", locale)
        + render_categories(
            recap,
            "daily-link",
            story_sids,
            playbook_index=None,
            playbook_cap=3,
            locale=locale,
        )
        + f'<p class="finish-line">{escape(copy["finish_daily"])}</p>'
        + subscribe_cta_html("daily_end", *copy["cta_daily"]),
        image=og_image,
        json_ld=[
            article_node(
                type_="NewsArticle",
                title=title,
                description=description,
                canonical=canonical,
                published=published,
                base_url=base_url,
                image=og_image,
            ),
            breadcrumb_node(
                base_url,
                [("Home", "/"), ("Daily recap", "/daily"), (day, source_path)],
            ),
        ],
        extra_css=DAILY_RECAP_CSS,
        lang=locale,
        alternate_links=i18n_alternates(base_url, page),
        language_links=i18n_language_links(page),
    )
    return clean_generated_i18n_html(html)


def render_i18n_weekly_page(
    base_url: str,
    page: dict,
    story_sids: set[str] | None = None,
    playbook_index: dict[str, dict] | None = None,
) -> str | None:
    source_path = str(page["source_path"])
    ident = source_path.rsplit("/", 1)[-1]
    source = load_json(WEEKLY_DIR / f"{ident}.json")
    if not isinstance(source, dict):
        print(f"warning: i18n weekly source missing path={source_path}", file=sys.stderr)
        return None

    artifact = page["artifact"]
    recap = localized_recap_overlay(source, artifact)
    week = str(recap["week"])
    locale = str(page["locale"])
    canonical_path = str(page["canonical_path"])
    canonical = f"{base_url}{canonical_path}"
    english_url = f"{base_url}{source_path}"
    cats = recap.get("categories") or []
    total = recap.get("article_count") or sum(len(c.get("articles") or []) for c in cats)
    start = str(recap.get("start") or "")
    end = str(recap.get("end") or "")
    title = squeeze(recap.get("title")) or f"Weekly recap — {week}"
    description = clip(squeeze(artifact.get("description")) or recap_description(recap), 250)
    published = iso_or_none(recap.get("generated_at"))
    copy = recap_copy(locale)
    archive_options = localized_archive_options("weekly", locale)
    og_rel = localized_og_rel(
        source_path,
        locale,
        title=title,
        stats=f"{total} articles · {len(cats)} categories",
        dateline=og_week_dateline(week, start, end),
        dek=og_dek(recap),
    )
    og_image = f"{base_url}{og_rel}" if og_rel else ""
    html = render_page(
        title=title,
        description=description,
        canonical=canonical,
        published=published,
        h1=copy["h1_weekly"],
        meta_line=meta_line_for(recap, locale),
        json_href=f"/api/weekly?week={week}",
        archive=render_archive_select(archive_options, f"/{locale}/weekly/{week}", copy["archive_week"]),
        recap_title=title,
        recap_range="",
        title_html=weekly_hero(recap, locale),
        intro_html=render_intro(recap, copy["tldr_weekly"]) + render_focus_widget(recap, locale),
        body_html=render_video(recap, "weekly", locale)
        + render_categories(
            recap,
            "weekly-link",
            story_sids,
            playbook_index=None,
            playbook_cap=5,
            locale=locale,
        )
        + f'<p class="weekly-close">{escape(copy["finish_weekly"])}</p>'
        + subscribe_cta_html("weekly_end", *copy["cta_weekly"]),
        image=og_image,
        json_ld=[
            article_node(
                type_="NewsArticle",
                title=title,
                description=description,
                canonical=canonical,
                published=published,
                base_url=base_url,
                image=og_image,
            ),
            breadcrumb_node(
                base_url,
                [("Home", "/"), ("Weekly recap", "/weekly"), (week, source_path)],
            ),
        ],
        extra_js=WEEKLY_RECAP_JS,
        extra_css=WEEKLY_RECAP_CSS,
        lang=locale,
        alternate_links=i18n_alternates(base_url, page),
        language_links=i18n_language_links(page),
    )
    return clean_generated_i18n_html(html)


def localize_chrome(html: str, locale: str, section: str) -> str:
    """Swap the English chrome of a rendered English page for ``locale``'s."""
    english = chrome_fragments(locales.DEFAULT, section)
    localized = chrome_fragments(locale, section)
    for name, fragment in english.items():
        if fragment not in html:
            if name not in ("json_label", "share_label"):
                print(f"warning: i18n page has no English chrome fragment={name}", file=sys.stderr)
            continue
        html = html.replace(fragment, localized[name])
    # Body links to the signup page preselect the page's email edition.
    return html.replace('href="/subscribe"', f'href="{render_home.localize(locale, "/subscribe")}"')


def localized_page_html(
    base_url: str,
    page: dict,
    story_sids: set[str],
    wiki: dict,
    i18n_pages: dict[str, list[dict]],
) -> str | None:
    """A storyline, topic or foundations page rendered from its translated
    fields, in the English page's layout. None for any other page kind."""
    surface, _, ident = str(page["source_path"]).strip("/").partition("/")
    if surface not in ("storyline", "topic", "foundations"):
        return None
    fields = i18n_fields.SURFACE_CONTRACTS[surface]["translated_fields"]
    data = i18n_fields.overlay(page["source"], page["artifact"], fields)
    if surface == "storyline":
        return storyline_page_html(base_url, data, story_sids, i18n_pages, card=page["source"])
    if surface == "topic":
        guide_fields = [f for f in fields if f == "question" or f.startswith("guide.")]
        if data.get("guide") and any(i18n_fields.value_at(data, address) == text for address, text in i18n_fields.entries(page["source"], guide_fields)):
            # A plan half in each language misleads: show the current English one and say so.
            data["guide"] = {**page["source"]["guide"], "lang": locales.DEFAULT}
            data["question"] = page["source"]["question"]
        pattern_fields = [f for f in fields if f.startswith("patterns.")]
        # A name can be the same in both languages; a pattern's text cannot.
        if data.get("patterns") and any(
            i18n_fields.value_at(data, address) == text
            for address, text in i18n_fields.entries(page["source"], pattern_fields)
            if address[-1] == "html"
        ):
            data["patterns"] = {**page["source"]["patterns"], "lang": locales.DEFAULT}
        return topic_page_html(base_url, ident, data, wiki.get("nodes") or {}, locale_topic_links(page["locale"]), i18n_pages)
    return foundation_page_html(base_url, ident, data, i18n_pages)


def localize_static_html_page(base_url: str, page: dict, built: str | None = None) -> str | None:
    """Turn an English-layout page into its locale-prefixed counterpart.

    ``built`` is the page already rendered from translated fields
    (``localized_page_html``). Without it the English page on disk is reused
    and only its title and description are translated; story pages still take
    this path.
    """
    source_path = str(page["source_path"])
    canonical_path = str(page["canonical_path"])
    locale = str(page["locale"])
    artifact = page["artifact"]
    if built is None:
        source_file = WEB_DIR / source_path.strip("/").replace("/", os.sep)
        source_file = source_file.with_suffix(".html")
        if not source_file.is_file():
            print(f"warning: i18n source html missing path={source_path}", file=sys.stderr)
            return None
        html = source_file.read_text(encoding="utf-8")
    else:
        html = built
    title = squeeze(artifact.get("title") or artifact.get("label") or artifact.get("name"))
    description = clip(squeeze(artifact.get("description")) or title, 250)
    canonical = f"{base_url}{canonical_path}"
    og_rel = localized_og_rel(source_path, locale, title=title)
    og_image = f"{base_url}{og_rel}" if og_rel else ""
    html = re.sub(r'<html lang="[^"]+">', f'<html lang="{escape(locale)}">', html, count=1)
    html = localize_chrome(html, locale, site_section_for_url(f"{base_url}{source_path}"))
    html = re.sub(
        r'<link rel="manifest" href="[^"]*" />',
        f'<link rel="manifest" href="{render_home.manifest_href(locale)}" />',
        html,
        count=1,
    )
    if title and built is None:
        old_title = re.search(r"<title>(.*?) \| LLM Digest</title>", html)
        if old_title:
            old_title_text = old_title.group(1)
            old_title_candidates = [old_title_text]
            for suffix in (" — Agent Builder Foundations", " — agent engineering", " — AI storyline"):
                if old_title_text.endswith(suffix):
                    old_title_candidates.append(old_title_text[: -len(suffix)])
                    break
            for old_text in old_title_candidates:
                html = html.replace(old_text, escape(title))
                unescaped_old_text = unescape(old_text)
                if unescaped_old_text != old_text:
                    html = html.replace(unescaped_old_text, title)
        else:
            html = re.sub(r"<title>.*?</title>", f"<title>{escape(title)} | LLM Digest</title>", html, count=1)
    if description and built is None:
        html = html_attr_replace(html, r'(<meta name="description" content=")[^"]*(" />)', description)
        html = html_attr_replace(html, r'(<meta property="og:description" content=")[^"]*(" />)', description)
        html = html_attr_replace(html, r'(<meta name="twitter:description" content=")[^"]*(" />)', description)
    if title:
        html = html_attr_replace(html, r'(<meta property="og:title" content=")[^"]*(" />)', title)
        html = html_attr_replace(html, r'(<meta name="twitter:title" content=")[^"]*(" />)', title)

    html = re.sub(
        r'(<link rel="canonical" href=")[^"]*(" />)',
        lambda m: f"{m.group(1)}{escape(canonical)}{m.group(2)}",
        html,
        count=1,
    )
    html = re.sub(
        r'\n(?:  <link rel="alternate" hreflang="[^"]+" href="[^"]+" />\n?)+',
        "\n" + render_i18n_alternate_links(base_url, page) + "\n",
        html,
        count=1,
    )
    html = html_attr_replace(html, r'(<meta property="og:url" content=")[^"]*(" />)', canonical)
    if og_image:
        html = html_attr_replace(html, r'(<meta property="og:image" content=")[^"]*(" />)', og_image)
        html = html_attr_replace(html, r'(<meta name="twitter:image" content=")[^"]*(" />)', og_image)
    html = html_attr_replace(html, r'(data-share-url=")[^"]*(")', canonical)
    if title:
        html = html_attr_replace(html, r'(data-share-title=")[^"]*(")', title)
    # The English page links to every translation; the translation links to
    # English and to the others, never to itself.
    first = [True]

    def language_links_once(_match) -> str:
        if first[0]:
            first[0] = False
            return render_i18n_language_action(page)
        return ""

    html = re.sub(
        r'\s*<a class="site-language-action" href="[^"]+" data-language-link [^>]*><span class="ico ico-globe" aria-hidden="true"></span><span>[^<]+</span></a>',
        lambda m: ("\n        " if first[0] else "") + language_links_once(m),
        html,
    )
    return clean_generated_i18n_html(html)


# Sections of the editorial catalog (lib/editorial-catalog.js) whose items have a
# translated static page. web/nav-updates.js marks the English item read from a
# localized page only through this attribute.
EDITORIAL_PAGE_SECTIONS = ("daily", "weekly", "storyline", "topic", "foundations", "community")
EDITORIAL_OPENED_RE = re.compile(r'(<html lang="[^"]+")(?: data-editorial-opened="[^"]*")?>')


def with_editorial_opened(html: str, href: str | None) -> str:
    """Set (or, with no href, remove) the catalog href a page marks read when opened."""
    attr = f' data-editorial-opened="{escape(href)}"' if href else ""
    return EDITORIAL_OPENED_RE.sub(lambda m: f"{m.group(1)}{attr}>", html, count=1)


def editorial_href(source_path: str) -> str | None:
    """The catalog href of an English page path, None for a page the catalog does not list."""
    section = source_path.strip("/").split("/", 1)[0]
    return source_path if section in EDITORIAL_PAGE_SECTIONS and source_path.count("/") >= 2 else None


TRANSLATION_BEHIND_RE = re.compile(r'\n      <p class="muted translation-behind">.*?</p>')


def with_translation_behind(html: str, locale: str, source_path: str) -> str:
    """Tell the reader, once, that the English page is newer than this translation."""
    ui = locales.ui(locale)
    notice = (
        f'\n      <p class="muted translation-behind">{escape(ui["page.translationBehind"])} '
        f'<a href="{escape(source_path)}" hreflang="{locales.DEFAULT}">{escape(ui["page.translationBehindLink"])}</a></p>'
    )
    marker = '<section id="recap">'
    return TRANSLATION_BEHIND_RE.sub("", html).replace(marker, marker + notice, 1)


def refresh_lagging_i18n_pages(written: set[Path]) -> int:
    """Update the chrome of every localized page this run did not render, and drop its opened mark.

    A translation whose English source changed is not re-rendered, so its page
    keeps the HTML of its last current render. It still gets today's bar, menu
    and footer, and opening it must not acknowledge the newer English version. A
    topic page gives advice, so it also says that the English page is newer.
    """
    changed = 0
    for code in locales.others(locales.DEFAULT):
        links = render_home.localized_links(code)
        for section in (*EDITORIAL_PAGE_SECTIONS, "story"):
            if section == "community":
                continue  # rendered and pruned in full by render_community_pages
            for path in (WEB_DIR / code / section).rglob("*.html"):
                if path in written:
                    continue
                html = path.read_text(encoding="utf-8")
                fresh = with_editorial_opened(html, None)
                if section == "topic":
                    fresh = with_translation_behind(fresh, code, f"/topic/{path.stem}")
                try:
                    fresh = site_chrome.refresh(fresh, code, lambda href, links=links: links.get(href, href))
                except ValueError as error:
                    print(f"warning: i18n page chrome not refreshed path={path.relative_to(WEB_DIR)}: {error}", file=sys.stderr)
                if fresh != html:
                    path.write_text(fresh, encoding="utf-8")
                    changed += 1
    return changed


def render_i18n_pages(
    base_url: str,
    i18n_pages: dict[str, list[dict]],
    story_sids: set[str] | None = None,
    playbook_index: dict[str, dict] | None = None,
    wiki: dict | None = None,
) -> list[tuple[str, str | None]]:
    """Render checked-in pre-translated pages under web/<locale>/.

    Only current artifacts reach this function (``collect_i18n_pages``), so each
    page it writes carries ``data-editorial-opened``.
    """
    rendered: list[tuple[str, str | None]] = []
    recap_pages: list[tuple[str, str, str]] = []
    written: set[Path] = set()
    for source_path, pages in sorted(i18n_pages.items()):
        for page in pages:
            page["siblings"] = [
                (str(o["locale"]), str(o["canonical_path"]), str(o.get("language_label") or o["locale"]))
                for o in pages
                if o is not page
            ]
        for page in pages:
            locale = str(page["locale"])
            artifact = page["artifact"]
            canonical_path = str(page["canonical_path"])
            if source_path.startswith("/daily/") and isinstance(artifact.get("categories"), list):
                html = render_i18n_daily_page(base_url, page, story_sids, playbook_index)
            elif source_path.startswith("/weekly/") and isinstance(artifact.get("categories"), list):
                html = render_i18n_weekly_page(base_url, page, story_sids, playbook_index)
            else:
                built = localized_page_html(base_url, page, story_sids or set(), wiki or {}, i18n_pages)
                html = localize_static_html_page(base_url, page, built)
            if html is None:
                continue
            html = with_editorial_opened(html, editorial_href(source_path))
            out_file = WEB_DIR / locale / source_path.strip("/").replace("/", os.sep)
            out_file = out_file.with_suffix(".html")
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(html, encoding="utf-8")
            written.add(out_file)
            lastmod = str(artifact.get("translated_at") or "")[:10] or None
            rendered.append((canonical_path, lastmod))
            recap_pages.append((locale, source_path, html))
    written |= write_i18n_recap_hubs(pick_i18n_recap_hubs(recap_pages))
    refresh_lagging_i18n_pages(written)
    return rendered


def pick_i18n_recap_hubs(pages: list[tuple[str, str, str]]) -> dict[tuple[str, str], tuple[str, str]]:
    """The newest rendered daily and weekly page per locale.

    ``pages`` holds ``(locale, source_path, html)``; the result maps
    ``(locale, kind)`` to ``(ident, html)``. Dates and ISO weeks sort as text.
    """
    hubs: dict[tuple[str, str], tuple[str, str]] = {}
    for locale, source_path, html in pages:
        parts = source_path.strip("/").split("/")
        if len(parts) != 2 or parts[0] not in {"daily", "weekly"}:
            continue
        kind, ident = parts
        if not (DATE_RE.match(ident) if kind == "daily" else WEEK_RE.match(ident)):
            continue
        current = hubs.get((locale, kind))
        if current is None or ident > current[0]:
            hubs[(locale, kind)] = (ident, html)
    return hubs


def write_i18n_recap_hubs(hubs: dict[tuple[str, str], tuple[str, str]]) -> set[Path]:
    """Write ``web/<locale>/<kind>/index.html`` for the bare ``/<locale>/daily``
    and ``/<locale>/weekly`` URLs (the welcome email's button, shared links).

    The copy keeps its dated canonical, so each edition stays one indexed URL;
    only the English ``/daily`` hub is canonical to itself.
    """
    written = set()
    for (locale, kind), (_ident, html) in sorted(hubs.items()):
        out_file = WEB_DIR / locale / kind / "index.html"
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(html, encoding="utf-8")
        written.add(out_file)
    return written


def section_dates(
    days: list[str], weeks: list[str], wiki: dict, foundations: dict, models: dict, skills: dict, storylines: dict
) -> dict[str, str]:
    """The day the content behind each section page last changed, from the data."""

    def latest(*values) -> str:
        return max((str(v)[:10] for v in values if v), default="")

    prices = ((models.get("sources") or {}).get("openrouter") or {}).get("catalog_checked_at")
    models_day = latest(models.get("generated_at"), prices)
    edition = load_json(PLAYBOOK_DIR / "latest.json") or {}
    dates = {
        "/daily": latest(*days),
        "/weekly": latest(*map(week_end_date, weeks)),
        "/storylines": latest(*(sl.get("last_updated") for sl in storylines.get("storylines") or [])),
        "/playbook": latest(edition.get("date"), edition.get("generated_at"), edition.get("updated_at")),
        "/map": latest(*(node.get("updated") for node in (wiki.get("nodes") or {}).values())),
        "/foundations": latest(*(concept.get("updated") for concept in (foundations.get("concepts") or {}).values())),
        "/models": models_day,
        "/models/compare": models_day,
        "/skills": latest(skills.get("generated_at")),
    }
    return {path: day for path, day in dates.items() if day}


def write_sitemap(
    base_url: str,
    days: list[str],
    weeks: list[str],
    stories: list[tuple[str, str | None]] | None = None,
    storylines: list[tuple[str, str | None]] | None = None,
    topics: list[tuple[str, str | None]] | None = None,
    foundations: list[tuple[str, str | None]] | None = None,
    models: list[tuple[str, str | None]] | None = None,
    i18n_pages: list[tuple[str, str | None]] | None = None,
    skills: list[tuple[str, str | None]] | None = None,
    community_pages: list[tuple[str, str | None]] | None = None,
    section_dates: dict[str, str] | None = None,
) -> int:
    """Write web/sitemap.xml; return the number of URLs.

    ``storylines`` are the ones in the served index and ``stories`` the indexed
    ones. A localized storyline or story is listed under the same rule: its page
    outlives the index, its entry does not. ``section_dates`` is when each
    section page's content last changed (:func:`section_dates`); a page without
    one, such as a hand-written page, says no date instead of a wrong one.
    """
    listed = {
        "storyline": {slug for slug, _ in storylines or []},
        "story": {sid for sid, _ in stories or []},
    }

    def is_listed(path: str) -> bool:
        kind, ident = path.split("/")[-2:]
        return kind not in listed or ident in listed[kind]

    i18n_pages = [(path, lastmod) for path, lastmod in i18n_pages or [] if is_listed(path)]
    dated = (section_dates or {}).get
    today = datetime.now(timezone.utc).date().isoformat()
    entries: list[tuple[str, str | None, str | None]] = [
        (f"{base_url}/", today, "hourly"),
        *(
            (f"{base_url}{locales.get(code).path_prefix}/", today, "hourly")
            for code in locales.others(locales.DEFAULT)
        ),
        (f"{base_url}/daily", dated("/daily"), "daily"),
        (f"{base_url}/weekly", dated("/weekly"), "weekly"),
        (f"{base_url}/subscribe", dated("/subscribe"), "monthly"),
        (f"{base_url}/storylines", dated("/storylines"), "daily"),
        (f"{base_url}/voices", dated("/voices"), "monthly"),
        (f"{base_url}/playbook", dated("/playbook"), "daily"),
    ]
    if topics:
        entries.append((f"{base_url}/map", dated("/map"), "weekly"))
        entries += [
            (f"{base_url}/topic/{slug}", lastmod, "weekly") for slug, lastmod in topics
        ]
    if foundations:
        entries.append((f"{base_url}/foundations", dated("/foundations"), "weekly"))
        entries += [
            (f"{base_url}/foundations/{slug}", lastmod, "monthly")
            for slug, lastmod in foundations
        ]
    if models:
        entries.append((f"{base_url}/models", dated("/models"), "daily"))
        entries.append((f"{base_url}/models/compare", dated("/models/compare"), "daily"))
        entries += [
            (f"{base_url}/models/{slug}", lastmod, "weekly") for slug, lastmod in models
        ]
    if skills:
        entries.append((f"{base_url}/skills", dated("/skills"), "daily"))
        entries += [
            (f"{base_url}{path}", lastmod, "daily") for path, lastmod in skills
        ]
    entries += [(f"{base_url}/daily/{d}", d, None) for d in days]
    # Weekly recaps: lastmod = the week's end date (Sunday) when derivable.
    for w in weeks:
        entries.append((f"{base_url}/weekly/{w}", week_end_date(w), None))
    entries += [
        (f"{base_url}/storyline/{slug}", lastmod, "daily")
        for slug, lastmod in storylines or []
    ]
    entries += [(f"{base_url}/story/{sid}", lastmod, None) for sid, lastmod in stories or []]
    entries += [(f"{base_url}{path}", lastmod, "weekly") for path, lastmod in i18n_pages]
    entries += [
        (f"{base_url}{path}", lastmod, "daily" if lastmod is None else None)
        for path, lastmod in community_pages or []
    ]

    rows = []
    for loc, lastmod, changefreq in entries:
        parts = [f"<loc>{escape(loc)}</loc>"]
        if lastmod:
            parts.append(f"<lastmod>{escape(lastmod)}</lastmod>")
        if changefreq:
            parts.append(f"<changefreq>{escape(changefreq)}</changefreq>")
        rows.append("  <url>" + "".join(parts) + "</url>")
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(rows)
        + "\n</urlset>\n"
    )
    (WEB_DIR / "sitemap.xml").write_text(xml, encoding="utf-8")
    return len(entries)


def write_robots(base_url: str) -> None:
    (WEB_DIR / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Skill Radar (/skills) - one static board page plus a page per family that
# appears on it, from data/skills/latest.json (pipeline/collect_skills.py,
# refreshed every 6h). Static by design: the board is a committed artifact that
# changes every few hours, so it costs nothing to pre-render, crawlers get real
# HTML, and no Worker route or R2 key is needed. Same reasoning as
# write_models_static_json, recorded in docs/ideas/agent-skill-radar.md.
# ---------------------------------------------------------------------------

SKILLS_DIR = ROOT / "data" / "skills"
SKILLS_HTML_DIR = WEB_DIR / "skills"

# Display names for the capability taxonomy slugs. Fallback is title-cased slug.
SKILL_CAPABILITY_LABELS = {
    "agent-ops": "Agent Ops",
    "browser-automation": "Browser Automation",
    "code-review": "Code Review",
    "codebase-navigation": "Codebase Navigation",
    "data-sql": "Data & SQL",
    "debugging": "Debugging",
    "dev-environment": "Dev Environment",
    "docs-files": "Documents & Files",
    "eval-benchmark": "Evals & Benchmarks",
    "frontend-design": "Frontend & Design",
    "git-vcs": "Git & VCS",
    "infra-deploy": "Infra & Deploy",
    "memory-context": "Memory & Context",
    "orchestration": "Orchestration",
    "product-planning": "Product & Planning",
    "refactor-architecture": "Refactor & Architecture",
    "research": "Research",
    "review-docs": "Docs Review",
    "security": "Security",
    "skill-authoring": "Skill Authoring",
    "testing": "Testing",
    "tooling-mcp": "Tooling & MCP",
    "writing": "Writing",
}

SKILLS_PAGE_CSS = """
  /* No separate headline here: the page name is the title. */
  .site-page-heading h1 { font-size: var(--title-size); }
  .skills {
    --skills-edge: var(--border);
    --skills-wash: var(--card);
    display: grid;
    gap: 2.25rem;
  }
  .skills-intro {
    font-family: var(--font-serif);
    font-size: 1.02rem;
    line-height: calc(1.6 + var(--lead, 0));
    color: var(--foreground);
    max-width: 68ch;
  }
  .skills-note {
    font-family: var(--font-sans);
    font-size: .8125rem;
    line-height: calc(1.5 + var(--lead, 0));
    color: var(--muted);
    border-left: 2px solid var(--warm);
    padding-left: 0.7rem;
    margin: 0;
    max-width: 68ch;
  }
  .skills-section { display: grid; gap: 0.9rem; }
  .skills-section > h2 {
    font-family: var(--font-display);
    font-size: 1.32rem;
    margin: 0;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid var(--border);
    letter-spacing: calc(-0.01em * var(--tight, 1));
  }
  .skills-section > h2 .skills-count {
    font-family: var(--font-sans);
    font-size: .8125rem;
    font-weight: 500;
    letter-spacing: 0;
    text-transform: none;
    color: var(--muted);
    margin-left: 0.5rem;
  }
  /* Proven setups: the six cards a reader should actually consider. */
  .skills-proven {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.7rem;
  }
  .skills-prov {
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--card);
    padding: 0.8rem 0.9rem;
    display: grid;
    gap: 0.28rem;
    align-content: start;
  }
  .skills-kicker {
    margin: 0;
    font-family: var(--font-sans);
    font-size: .8125rem;
    letter-spacing: 0;
    text-transform: none;
    color: var(--accent);
  }
  .skills-prov h3 {
    overflow-wrap: anywhere;
    font-family: var(--font-display);
    font-size: 1rem;
    margin: 0;
    line-height: calc(1.22 + var(--lead, 0));
  }
  .skills-prov h3 a { color: var(--foreground); text-decoration: none; }
  .skills-prov h3 a:hover { text-decoration: underline; }
  .skills-prov-skill {
    margin: 0;
    font-family: var(--font-sans);
    font-size: .8125rem;
    color: var(--muted);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .skills-prov-skill code {
    font-family: var(--font-code);
    font-size: .75rem;
    color: var(--foreground);
  }
  .skills-prov-meta {
    margin: 0;
    font-family: var(--font-sans);
    font-size: .75rem;
    color: var(--muted);
    font-variant-numeric: tabular-nums;
  }
  /* Capability tiles: 16 compact entries, one screen. */
  .skills-tiles {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.5rem;
  }
  .skills-tile {
    display: grid;
    gap: 0.12rem;
    border: 1px solid var(--border);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.5rem 0.6rem;
    text-decoration: none;
    color: inherit;
    min-width: 0;
  }
  .skills-tile:hover { background: var(--card); }
  .skills-tile[data-lens="adjacent"] { border-left-color: var(--warm); }
  .skills-tile-cap {
    font-family: var(--font-sans);
    font-size: .8125rem;
    letter-spacing: 0;
    text-transform: none;
    color: var(--muted);
  }
  .skills-tile b {
    font-family: var(--font-sans);
    font-size: .875rem;
    font-weight: 600;
    line-height: calc(1.25 + var(--lead, 0));
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .skills-tile-skill {
    font-family: var(--font-sans);
    font-size: .75rem;
    color: var(--muted);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* Rising: compact rows, not cards. */
  .skills-rise { list-style: none; margin: 0; padding: 0; display: grid; }
  .skills-rise li {
    display: grid;
    grid-template-columns: minmax(0, 1.15fr) minmax(0, 1.35fr) auto;
    gap: 0.75rem;
    align-items: baseline;
    padding: 0.45rem 0;
    border-bottom: 1px solid var(--border);
    font-family: var(--font-sans);
    font-size: .875rem;
  }
  .skills-rise a { color: var(--foreground); text-decoration: none; }
  .skills-rise a:hover { text-decoration: underline; }
  .skills-rise-why { color: var(--muted); font-size: .8125rem; }
  .skills-rise-meta {
    color: var(--muted);
    font-size: .75rem;
    text-align: right;
    white-space: nowrap;
  }
  /* Progressive disclosure: long tables live behind a summary.
     The Oat component layer styles every <details> as a bordered card, so the
     disclosure rows would read as disabled buttons; neutralize it here. */
  .skills-details,
  .skills-how {
    border: 0;
    border-top: 1px solid var(--border);
    border-radius: var(--radius-control);
    overflow: visible;
    padding: 0;
    margin: 0;
  }
  .skills-details > summary,
  .skills-how > summary {
    cursor: pointer;
    font-family: var(--font-sans);
    font-size: .8125rem;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 1rem;
    list-style: none;
    padding: 0.6rem 0;
    margin: 0;
    background: none;
  }
  .skills-details > summary::-webkit-details-marker,
  .skills-how > summary::-webkit-details-marker { display: none; }
  .skills-details > summary::after,
  .skills-how > summary::after { content: "+"; transform: none; }
  .skills-details[open] > summary::after,
  .skills-how[open] > summary::after { content: "-"; }
  .skills-details > summary:hover,
  .skills-how > summary:hover { color: var(--foreground); }
  .skills-details > *:not(summary),
  .skills-how > *:not(summary) { margin: 0.85rem 0 0; }
  .skills-details[open] > *:not(summary),
  .skills-how[open] > *:not(summary) { animation: none; }
  .skills-table {
    width: 100%;
    border-collapse: collapse;
    font-family: var(--font-sans);
    font-size: .875rem;
  }
  .skills-table th {
    text-align: left;
    font-size: .8125rem;
    letter-spacing: 0;
    text-transform: none;
    color: var(--muted);
    font-weight: 600;
    padding: 0 0.6rem 0.4rem 0;
    border-bottom: 1px solid var(--border);
  }
  .skills-table td {
    padding: 0.45rem 0.6rem 0.45rem 0;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
  }
  .skills-table td.skills-num { text-align: right; font-variant-numeric: tabular-nums; }
  .skills-table a { color: var(--foreground); text-decoration: none; }
  .skills-table a:hover { text-decoration: underline; }
  .skills-ports {
    font-family: var(--font-sans);
    font-size: .75rem;
    color: var(--muted);
    white-space: nowrap;
    margin-left: 0.35rem;
  }
  .skills-muted { color: var(--muted); }
  .skills-table td .skills-badge { margin-left: 0.4rem; vertical-align: 1px; }
  .skills-badges { display: flex; flex-wrap: wrap; gap: 0.3rem; }
  .skills-badge {
    font-family: var(--font-sans);
    font-size: .8125rem;
    letter-spacing: 0;
    text-transform: none;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 0.08rem 0.45rem;
    color: var(--muted);
  }
  .skills-new { margin-left: 0.3rem; border-color: transparent; background: color-mix(in srgb, var(--signal) 14%, transparent); color: var(--signal); font-weight: 600; }
  .skills-badge[data-lens="core"] { border-color: var(--accent); color: var(--accent); }
  .skills-badge[data-lens="adjacent"] { border-color: var(--warm); color: var(--warm); }
  .skills-how {
    font-family: var(--font-sans);
    font-size: .8125rem;
    line-height: calc(1.55 + var(--lead, 0));
    color: var(--muted);
  }
  .skills-how summary { cursor: pointer; color: var(--foreground); }
  .skills-how ul { margin: 0.6rem 0 0; padding-left: 1.1rem; }
  .skills-detail { display: grid; gap: 1.4rem; }
  .skills-facts-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(9rem, 1fr));
    gap: 0.8rem;
  }
  .skills-fact {
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.6rem 0.7rem;
    display: grid;
    gap: 0.15rem;
  }
  .skills-fact span {
    font-family: var(--font-sans);
    font-size: .8125rem;
    letter-spacing: 0;
    text-transform: none;
    color: var(--muted);
  }
  .skills-fact b { font-family: var(--font-display); font-size: 1.18rem; font-weight: 600; }
  @media (max-width: 900px) {
    .skills-proven { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .skills-tiles { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 640px) {
    .skills-proven { grid-template-columns: 1fr; }
    .skills-rise li { grid-template-columns: 1fr; gap: 0.1rem; }
    .skills-rise-meta { text-align: left; }
  }
  /* Under 760px the tables become stacked rows: a 6-column grid is unreadable on
     a phone, and the feed is where most of this traffic lands. */
  @media (max-width: 760px) {
    .skills-table, .skills-table tbody { display: block; }
    .skills-table thead { display: none; }
    .skills-table tr {
      display: flex;
      flex-wrap: wrap;
      gap: 0.15rem 0.9rem;
      padding: 0.6rem 0;
      border-bottom: 1px solid var(--border);
    }
    .skills-table td { border: 0; padding: 0; }
    .skills-table td[data-label="Setup"] { flex: 1 0 100%; }
    .skills-table td[data-label="Main capability"],
    .skills-table td[data-label="Author"] { flex: 1 0 100%; }
    .skills-table td::before {
      content: attr(data-label);
      font-size: .8125rem;
      letter-spacing: 0;
      text-transform: none;
      color: var(--muted);
      margin-right: 0.35rem;
    }
    .skills-table td[data-label="Setup"]::before { display: none; }
    .skills-table td.skills-num { text-align: left; }
  }
"""


def load_skills_artifact() -> dict:
    payload = load_json(SKILLS_DIR / "latest.json") or {}
    return payload if isinstance(payload, dict) else {}


def _skills_compact(value) -> str:
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return "0"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M"
    if number >= 1_000:
        return f"{number / 1_000:.1f}k"
    return str(number)


def _skills_noun(count, singular: str) -> str:
    try:
        number = int(count or 0)
    except (TypeError, ValueError):
        number = 0
    return f"{number} {singular}" if number == 1 else f"{number} {singular}s"


def _skills_pct(value) -> str:
    try:
        return f"{float(value or 0) * 100:.1f}%"
    except (TypeError, ValueError):
        return "0%"


def _skill_capability_label(slug: str) -> str:
    return SKILL_CAPABILITY_LABELS.get(slug or "", (slug or "uncategorized").replace("-", " ").title())


def _skills_lens_badge(lens: str) -> str:
    if lens not in ("core", "adjacent"):
        return ""
    return f'<span class="skills-badge" data-lens="{escape(lens)}">{escape(lens)}</span>'


def _skills_entry_url(entry: dict) -> str:
    return f"/skills/{entry['id']}"


def _skills_entry_link(entry: dict, text: str) -> str:
    """``text`` linked to the entry's family page, or plain when the entry has none.

    A family page is rendered from an entry with an ``id`` (``_skills_referenced``).
    A practitioner row written before 2026-12-07 has none.
    """
    if not entry.get("id"):
        return escape(text)
    return f'<a href="{escape(_skills_entry_url(entry))}">{escape(text)}</a>'


def _skills_table(rows: list[dict], columns: list[tuple[str, str]]) -> str:
    head = "".join(f"<th>{escape(label)}</th>" for _, label in columns)
    body = ""
    for row in rows:
        cells = ""
        for key, label in columns:
            value = row.get(key, "")
            if key == "setup":
                name = row.get("lead") or row.get("setup") or row.get("id") or ""
                extra = (
                    f' <span class="skills-ports">+{_skills_noun(row["ports"], "port")}</span>'
                    if row.get("ports")
                    else ""
                )
                cells += (
                    f'<td data-label="{escape(label)}">'
                    f'{_skills_entry_link(row, str(name))}{extra}'
                    f'{_skills_lens_badge(row.get("lens") or "")}</td>'
                )
            elif key == "top_capability":
                # Older artifacts predate `dominant_capability`; fall back to the
                # first labelled group rather than rendering an em dash.
                capability = row.get("dominant_capability") or next(
                    iter(row.get("capabilities") or []), None
                )
                text = _skill_capability_label(capability) if capability else "—"
                cells += f'<td data-label="{escape(label)}">{escape(text)}</td>'
            elif key == "practitioner":
                cells += f'<td data-label="{escape(label)}" class="skills-muted">{escape(str(value or ""))}</td>'
            elif key == "capability_count":
                count = len(row.get("capabilities") or [])
                cells += f'<td data-label="{escape(label)}" class="skills-num">{count or 0}</td>'
            elif key in ("stars", "unique_skills", "ports"):
                cells += f'<td data-label="{escape(label)}" class="skills-num">{escape(_skills_compact(value))}</td>'
            elif key == "fork_ratio":
                cells += f'<td data-label="{escape(label)}" class="skills-num">{escape(_skills_pct(value))}</td>'
            else:
                cells += f'<td data-label="{escape(label)}">{escape(str(value or ""))}</td>'
        body += f"<tr>{cells}</tr>"
    return (
        '<table class="skills-table">'
        f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"
    )


def _skills_updated(value: str | None) -> str:
    parsed = parse_dt(value) if value else None
    if not parsed:
        return "unknown"
    return parsed.strftime("%-d %b %Y, %H:%M UTC")


def _skills_proven_card(entry: dict) -> str:
    capability = entry.get("dominant_capability")
    kicker = _skill_capability_label(capability) if capability else "Setup"
    name = entry.get("lead") or entry.get("id") or ""
    skill = entry.get("flagship_skill")
    facts = [
        _skills_noun(entry.get("unique_skills"), "skill"),
        f"{_skills_pct(entry.get('fork_ratio'))} forks",
        _skills_noun(len(entry.get("capabilities") or []), "group"),
    ]
    if entry.get("ports"):
        facts.insert(2, _skills_noun(entry["ports"], "port"))
    skill_line = (
        f'<p class="skills-prov-skill">flagship skill <code>{escape(str(skill))}</code></p>'
        if skill
        else ""
    )
    return (
        '<article class="skills-prov">'
        f'<p class="skills-kicker">{escape(kicker)}</p>'
        f'<h3><a href="{escape(_skills_entry_url(entry))}">{escape(name)}</a></h3>'
        f"{skill_line}"
        f'<p class="skills-prov-meta">{escape(" · ".join(facts))}</p>'
        f'<div class="skills-badges">{_skills_lens_badge(entry.get("lens") or "")}</div>'
        "</article>"
    )


def _skills_capability_tile(item: dict) -> str:
    representative = item.get("representative") or {}
    skill = representative.get("skill") or {}
    name = str(representative.get("lead") or representative.get("id") or "")
    skill_line = (
        f'<span class="skills-tile-skill">{escape(str(skill.get("name") or ""))}</span>'
        if skill.get("name")
        else ""
    )
    return (
        f'<a class="skills-tile" data-lens="{escape(item.get("lens") or "")}"'
        f' href="{escape(_skills_entry_url(representative))}" title="{escape(name)}">'
        f'<span class="skills-tile-cap">{escape(_skill_capability_label(item.get("capability") or ""))}</span>'
        f"<b>{escape(name)}</b>{skill_line}</a>"
    )


def _skills_rising_row(entry: dict) -> str:
    capability = entry.get("dominant_capability")
    meta = [
        _skill_capability_label(capability) if capability else "",
        _skills_noun(entry.get("unique_skills"), "skill"),
    ]
    new = (
        f' <span class="skills-badge skills-new" title="Repository created {page_seeds.short_day(entry["new"]["date"])}">New</span>'
        if entry.get("new")
        else ""
    )
    return (
        "<li>"
        f'<span><a href="{escape(_skills_entry_url(entry))}">{escape(str(entry.get("lead") or entry.get("id") or ""))}</a>{new}</span>'
        f'<span class="skills-rise-why">{escape(entry.get("reason") or "")}</span>'
        f'<span class="skills-rise-meta">{escape(" · ".join(bit for bit in meta if bit))}</span>'
        "</li>"
    )


def skills_board_body(artifact: dict) -> str | None:
    lanes = artifact.get("lanes") or {}
    shelf = lanes.get("shelf") or []
    rising = lanes.get("rising") or []
    practitioners = lanes.get("practitioners") or []
    capabilities = artifact.get("capabilities") or []
    counts = artifact.get("counts") or {}
    if not shelf and not rising and not capabilities:
        return None

    parts: list[str] = ['<div class="skills">']
    parts.append(
        '<p class="skills-intro">Which agent skills are actually being adopted, '
        "ranked by momentum and adoption rather than raw stars. A setup is one "
        "repository or a family of ports of it. Start with the proven ones, then "
        "browse by the job you need done.</p>"
    )

    # 1. Proven first: six cards, full table behind a summary.
    if shelf:
        top = shelf[:6]
        parts.append(
            '<section class="skills-section"><h2>Proven setups'
            f'<span class="skills-count">top {len(top)} of {len(shelf)}</span></h2>'
            f'<div class="skills-proven">{"".join(_skills_proven_card(entry) for entry in top)}</div>'
            '<details class="skills-details">'
            f"<summary>All {len(shelf)} setups, side by side</summary>"
            + _skills_table(
                shelf,
                [
                    ("setup", "Setup"),
                    ("top_capability", "Main capability"),
                    ("capability_count", "Groups"),
                    ("unique_skills", "Skills"),
                    ("fork_ratio", "Forks"),
                    ("stars", "Stars"),
                ],
            )
            + "</details></section>"
        )

    # 2. Then discovery by job, as 16 compact tiles.
    if capabilities:
        parts.append(
            '<section class="skills-section"><h2>Browse by capability'
            f'<span class="skills-count">{len(capabilities)} groups</span></h2>'
            f'<div class="skills-tiles">{"".join(_skills_capability_tile(item) for item in capabilities)}</div>'
            "</section>"
        )

    # 3. Rising as compact rows: timely, but secondary to what has held up.
    if rising:
        parts.append(
            '<section class="skills-section" id="rising"><h2>Rising this week'
            f'<span class="skills-count">{len(rising)}</span></h2>'
            f'<ul class="skills-rise">{"".join(_skills_rising_row(entry) for entry in rising)}</ul>'
            "</section>"
        )
    else:
        parts.append(
            '<section class="skills-section" id="rising"><h2>Rising this week</h2>'
            '<p class="skills-note">No setup cleared the momentum bar this week. '
            "The proven list is unchanged; velocity needs a quiet week to show a rise.</p>"
            "</section>"
        )

    # 4. Practitioners only when port counts actually differ.
    ported = [row for row in practitioners if int(row.get("ports") or 0) > 0]
    if len(ported) >= 2:
        parts.append(
            '<details class="skills-details">'
            f"<summary>Practitioners ranked by ports ({len(practitioners)})</summary>"
            '<p class="skills-note">A port is someone else re-implementing the same '
            "setup for another harness, so it is the strongest adoption signal we can "
            "observe.</p>"
            + _skills_table(
                practitioners,
                [
                    ("setup", "Setup"),
                    ("practitioner", "Author"),
                    ("ports", "Ports"),
                    ("stars", "Stars"),
                ],
            )
            + "</details>"
        )

    parts.append(
        '<details class="skills-how"><summary>How this is ranked</summary><ul>'
        "<li>Discovery is a union of GitHub repo searches (new-and-fast repos, "
        "topic-tagged repos, and name-family ports), never a single query.</li>"
        "<li>One skill is counted once even when a repo vendors it for many "
        "harnesses; the copy count is portability, not popularity.</li>"
        "<li>Stars are shown but never ranked. Adoption is fork ratio, because "
        "installing a skill means copying it.</li>"
        "<li>Ranking families lets a ported setup be measured as one concept "
        "instead of many small repos.</li>"
        "<li>A capability group is shown only when at least two skills in the "
        "setup name that capability, and the most focused setup wins the group: "
        "two matches out of five skills beats four out of four hundred.</li>"
        "<li>Core means the capability serves agent and platform engineering; "
        "adjacent means useful but broader. Off-lens setups are not listed at "
        "all.</li>"
        f"<li>{int(counts.get('off_lens_excluded') or 0)} setups were excluded for "
        "being outside the platform/agent-engineering lens.</li>"
        "</ul></details>"
    )
    parts.append("</div>")
    return "".join(parts)


def render_skills_page(base_url: str, artifact: dict) -> bool:
    body = skills_board_body(artifact)
    if body is None:
        return False
    canonical = f"{base_url}/skills"
    generated = iso_or_none(artifact.get("generated_at"))
    counts = artifact.get("counts") or {}
    updated = _skills_updated(generated)
    html = render_page(
        title="Skill Radar · agent skills ranked by adoption",
        description=(
            "Agent skills for Claude Code, Codex, pi and other harnesses, ranked "
            "by momentum and adoption instead of raw stars, with the repositories "
            "they come from."
        ),
        canonical=canonical,
        published=generated,
        h1="Skill Radar",
        meta_line=(
            f"Updated {updated} · {int(counts.get('records') or 0)} setups tracked · "
            f"{int(counts.get('capabilities') or 0)} capability groups"
        ),
        json_href="",
        archive="",
        recap_title="Skill Radar",
        recap_range="",
        title_html="<!-- hero is inside the .skills body -->",
        intro_html="<!-- intro is inside the .skills body -->",
        body_html=body,
        extra_css=SKILLS_PAGE_CSS,
        og_type="website",
        json_ld=[
            breadcrumb_node(base_url, [("Home", "/"), ("Skill Radar", "/skills")]),
        ],
    )
    SKILLS_HTML_DIR.mkdir(parents=True, exist_ok=True)
    (SKILLS_HTML_DIR / "index.html").write_text(html, encoding="utf-8")
    return True


def _skills_referenced(artifact: dict) -> dict[str, dict]:
    lanes = artifact.get("lanes") or {}
    entries: dict[str, dict] = {}
    for lane in ("rising", "shelf", "practitioners"):
        for entry in lanes.get(lane) or []:
            if entry.get("id"):
                entries.setdefault(entry["id"], entry)
    for item in artifact.get("capabilities") or []:
        for entry in [item.get("representative")] + list(item.get("alternates") or []):
            if entry and entry.get("id"):
                entries.setdefault(entry["id"], entry)
    return entries


def skill_detail_body(entry: dict) -> str:
    members = entry.get("members") or []
    facts = [
        ("Stars", _skills_compact(entry.get("stars"))),
        ("Forks", _skills_compact(entry.get("forks"))),
        ("Fork ratio", _skills_pct(entry.get("fork_ratio"))),
        ("Skills", _skills_compact(entry.get("unique_skills"))),
        ("Ports", str(int(entry.get("ports") or 0))),
        ("Repos", str(len(members))),
    ]
    if entry.get("age_days") is not None:
        facts.append(("Age", f"{int(entry['age_days'])}d"))
    facts_grid = "".join(
        f'<div class="skills-fact"><span>{escape(label)}</span><b>{escape(value)}</b></div>'
        for label, value in facts
    )
    caps = "".join(
        f'<span class="skills-badge">{escape(_skill_capability_label(capability))}</span>'
        for capability in entry.get("capabilities") or []
    )
    rows = "".join(
        "<tr>"
        f'<td><a href="https://github.com/{escape(str(member))}" rel="noopener">{escape(str(member))}</a></td>'
        "</tr>"
        for member in members
    )
    return (
        '<div class="skills skills-detail">'
        f'<p class="skills-intro">{escape(entry.get("reason") or "")}</p>'
        f'<div class="skills-facts-grid">{facts_grid}</div>'
        f'<div class="skills-badges">{_skills_lens_badge(entry.get("lens") or "")}{caps}</div>'
        '<section class="skills-section"><h2>Repositories</h2>'
        f'<table class="skills-table"><tbody>{rows}</tbody></table></section>'
        '<p class="skills-how"><a href="/skills">All skills</a></p>'
        "</div>"
    )


def render_skill_pages(base_url: str, artifact: dict) -> list[tuple[str, str | None]]:
    entries = _skills_referenced(artifact)
    SKILLS_HTML_DIR.mkdir(parents=True, exist_ok=True)
    generated = iso_or_none(artifact.get("generated_at"))
    lastmod = (generated or "")[:10] or None
    pages: list[tuple[str, str | None]] = []
    for slug, entry in entries.items():
        canonical = f"{base_url}/skills/{slug}"
        description = (
            f"{entry.get('lead')}: {int(entry.get('unique_skills') or 0)} agent skills, "
            f"{int(entry.get('stars') or 0)} stars, {int(entry.get('ports') or 0)} independent ports."
        )
        html = render_page(
            title=f"{entry.get('lead')} · Skill Radar",
            description=description,
            canonical=canonical,
            published=generated,
            h1=str(entry.get("lead") or slug),
            meta_line=f"{int(entry.get('unique_skills') or 0)} skills · {_skills_compact(entry.get('stars'))} stars",
            json_href="",
            archive="",
            recap_title=str(entry.get("lead") or slug),
            recap_range="",
            title_html="<!-- hero is inside the .skills body -->",
            intro_html="<!-- intro is inside the .skills body -->",
            body_html=skill_detail_body(entry),
            extra_css=SKILLS_PAGE_CSS,
            og_type="website",
            json_ld=[
                breadcrumb_node(
                    base_url,
                    [("Home", "/"), ("Skill Radar", "/skills"), (str(entry.get("lead") or slug), f"/skills/{slug}")],
                )
            ],
        )
        (SKILLS_HTML_DIR / f"{slug}.html").write_text(html, encoding="utf-8")
        pages.append((f"/skills/{slug}", lastmod))
    keep = set(entries)
    for path in SKILLS_HTML_DIR.glob("*.html"):
        if path.name == "index.html":
            continue
        if path.stem not in keep:
            path.unlink()
    return pages


def write_skills_static_json(artifact: dict) -> int:
    """Emit the board as STATIC JSON, not an API.

    The board is a committed artifact that only changes on the 6h refresh, so
    there is nothing to compute per request. Static also keeps the Worker route
    table and R2 key list untouched.
    """
    lanes = artifact.get("lanes") or {}

    def client_entry(entry: dict) -> dict:
        # `members` is the audit list of repo names; the client only needs the
        # numbers. Keeping it would roughly double the payload for no surface use.
        return {key: value for key, value in entry.items() if key != "members"}

    payload = {
        "generated_at": artifact.get("generated_at"),
        "counts": artifact.get("counts") or {},
        "lanes": {
            "rising": [client_entry(entry) for entry in lanes.get("rising") or []],
            "shelf": [client_entry(entry) for entry in lanes.get("shelf") or []],
            "practitioners": [client_entry(entry) for entry in lanes.get("practitioners") or []],
        },
        "capabilities": artifact.get("capabilities") or [],
    }
    full_path = WEB_DIR / "skills-data.json"
    full_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return full_path.stat().st_size


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base-url", default=DEFAULT_BASE_URL, help="public site origin for canonical/sitemap URLs")
    args = ap.parse_args()
    base_url = args.base_url.rstrip("/")

    stories = load_store()
    story_sids = set(stories)

    storyline_details = load_storyline_details()
    index = load_json(STORYLINES_DIR / "index.json") or {}
    active_slugs = {
        str(s.get("slug"))
        for s in (index.get("storylines") or [])
        if isinstance(s, dict) and s.get("slug")
    }
    # Member sids per active storyline — lets a superseded slug-fork redirect to
    # the live thread it duplicates (orphan detail files are never pruned).
    active_members = {
        str(s.get("slug")): {str(x) for x in (s.get("member_sids") or [])}
        for s in (index.get("storylines") or [])
        if isinstance(s, dict) and s.get("slug")
    }
    narrated = storyline_slugs_where(is_narrated)
    storyline_of = storyline_membership([sl for sl in storyline_details if str(sl.get("slug")) in narrated])

    playbook_index = load_json(PLAYBOOK_DIR / "source-index.json") or {}
    if not isinstance(playbook_index, dict):
        playbook_index = {}
    wiki = load_wiki()
    foundations = load_foundations()
    links = locale_topic_links(locales.DEFAULT)
    i18n_page_map = collect_i18n_pages(
        stories,
        storyline_details,
        wiki,
        foundations,
        superseded_storyline_slugs(storyline_details, index),
    )

    days = render_daily_pages(base_url, story_sids, playbook_index, i18n_page_map)
    weeks = render_weekly_pages(base_url, story_sids, playbook_index, i18n_page_map)
    community_pages = render_community_pages(base_url)
    story_pages, noindexed = render_story_pages(
        base_url,
        stories,
        storyline_of,
        i18n_page_map,
        links,
        cited_stories(links, {slug: sids for slug, sids in active_members.items() if slug in narrated}),
    )
    storyline_pages = render_storyline_pages(
        base_url,
        storyline_details,
        active_slugs,
        story_sids,
        active_members,
        i18n_page_map,
        storyline_slugs_where(is_rejected),
    )
    topic_pages = render_topic_pages(base_url, wiki, links, i18n_page_map)
    has_map = render_map_page(base_url, wiki, links)
    foundation_pages = render_foundation_pages(base_url, foundations, i18n_page_map)
    has_foundations = render_foundations_page(base_url, foundations)
    models_artifact = load_models_artifact()
    model_pages = render_model_pages(base_url, models_artifact)
    write_models_static_json(models_artifact)
    skills_artifact = load_skills_artifact()
    whats_new.mark_skills(
        skills_artifact,
        whats_new.data_day(models_artifact, skills_artifact),
        whats_new.load_windows()["skill_days"],
    )
    has_skills = render_skills_page(base_url, skills_artifact)
    skill_pages = render_skill_pages(base_url, skills_artifact) if has_skills else []
    if has_skills:
        write_skills_static_json(skills_artifact)
    i18n_pages = render_i18n_pages(base_url, i18n_page_map, story_sids, playbook_index, wiki)
    n_urls = write_sitemap(
        base_url,
        days,
        weeks,
        story_pages,
        storyline_pages,
        topic_pages,
        foundation_pages,
        model_pages,
        i18n_pages,
        skills=skill_pages,
        community_pages=community_pages,
        section_dates=section_dates(days, weeks, wiki, foundations, models_artifact, skills_artifact, index),
    )
    write_robots(base_url)
    seeded = seed_feed_shell(base_url, story_sids, models_artifact, skills_artifact)
    llms_txt.write(ROOT / "data", WEB_DIR, base_url, models_artifact)
    og_cards.prune()
    print(
        f"static pages rendered: {len(days)} daily, {len(weeks)} weekly, "
        f"{len(story_pages) + noindexed} story ({noindexed} noindex), "
        f"{len(storyline_details)} storyline ({len(storyline_pages)} active), "
        f"{len(topic_pages)} topic ({'map' if has_map else 'no map'}), "
        f"{len(foundation_pages)} foundation ({'index' if has_foundations else 'no index'}), "
        f"{len(model_pages)} model detail, "
        f"{len(i18n_pages)} i18n "
        "-> web/daily/, web/weekly/, web/story/, web/storyline/, web/topic/, web/foundations/, web/models/"
    )
    print(f"feed_seed_items={seeded} og_cards_dir=web/og")
    print(f"sitemap: web/sitemap.xml ({n_urls} urls), robots: web/robots.txt")
    if not days and not weeks and not story_pages and not storyline_pages:
        print("warning: no recaps or stories found; nothing rendered", file=sys.stderr)


if __name__ == "__main__":
    main()
