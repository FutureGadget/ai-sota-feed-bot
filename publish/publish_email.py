#!/usr/bin/env python3
"""Email digest publisher — daily finishable brief to the subscriber list.

Uses committed artifacts as input and a secrets-gated no-op contract
(no ``EMAIL_API_KEY`` => render nothing, send
nothing, touch no state). A third-party newsletter provider (Buttondown or
Resend) owns the subscriber list, double-opt-in, unsubscribe and compliance —
no subscriber PII ever lives in this repo. We only hold an API key in env and
POST a rendered broadcast.

The daily brief carries the **curated daily recap** (``data/daily/latest.json`` —
the very same editorial recap the ``/daily`` page serves: an intro, highlights,
and themed categories) so the email and the page show the same content, plus a
"Continuing threads" block of storylines that **moved since the last send**.
That delta is computed against a committed cursor (``data/email/state.json``,
mirroring ``data/health/alerts_state.json``) using the *content-based* storyline
signal ``last_updated`` — never ``generated_at``, which the 5-hourly rebuild
bumps every run (see ``api/updates.js`` for the same pattern).

The daily idempotency guard keys off the **recap's own date**, not the calendar
day: the email sends the latest committed recap once and re-sends only when a
newer recap appears (no new recap ⇒ clean no-op, never the raw feed).

Usage:
    python3 publish/publish_email.py --kind daily            # send (if configured)
    python3 publish/publish_email.py --kind daily --dry-run  # render to stdout only
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import html
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.build_skill_lab import (  # noqa: E402
    build_store as validate_skill_lab_store,
    validate_record as validate_skill_lab_record,
)
from pipeline.story_store import story_sid  # noqa: E402
sys.path.insert(0, str(ROOT / "pipeline"))
import brief_archive  # noqa: E402
import community  # noqa: E402
import locales  # noqa: E402
import recap_i18n  # noqa: E402
from source_labels import source_name  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import email_editions  # noqa: E402
import resend_topics  # noqa: E402

STATE_PATH = ROOT / "data" / "email" / "state.json"
SKILL_LAB_DIR = ROOT / "data" / "playbook" / "lab"
SKILL_LAB_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,79}$")
SKILL_LAB_ID_RE = re.compile(r"^lab-[a-z0-9][a-z0-9-]{0,76}$")
SKILL_LAB_SHA256_RE = re.compile(r"^[a-f0-9]{64}$")
SKILL_LAB_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SKILL_LAB_SUMMARY_FIELDS = (
    "schema_version",
    "id",
    "slug",
    "pilot_edition",
    "pilot_size",
    "state",
    "date",
    "generated_at",
    "featured_until",
    "title",
    "question",
    "summary",
)
DEFAULTS = {
    "enabled": False,
    "provider": "buttondown",
    "from_name": "LLM Digest",
    "site_base": "https://www.llm-digest.com",
    "utm_source": "email",
    "daily": {"max_items": 12, "max_threads": 3, "full_items_per_theme": 2},
    "weekly": {"max_threads": 12, "articles_per_category": 3, "max_wiki": 4, "max_favorites": 3},
}

# Invisible filler appended after the preheader so the body's first visible line
# doesn't bleed into the inbox preview after the snippet (the standard hack:
# zero-width joiners + non-breaking spaces, which render as nothing).
PREHEADER_PAD = "&#847;&zwnj;&nbsp;" * 40


# --------------------------------------------------------------------------- #
# Locale copy. The English recap is the source of truth; the Korean email reads
# the agent-written translation (data/i18n/ko/<kind>/<id>.json) and these labels.
# --------------------------------------------------------------------------- #
LOCALES = locales.LOCALES
EMAIL_COPY = {
    "en": {
        "daily_subject": "{top} · {n} picks, ~{mins} min",
        "weekly_subject": "{top} · Your AI week, {range}",
        "daily_h1": "Your AI brief",
        "daily_meta": "{n} picks · {cats} theme{s} · ~{mins} min · one shared ranking, no filter bubble",
        "tldr": "In 30 seconds",
        "video_daily": "Watch the 2-minute explainer",
        "video_weekly": "Watch the weekly explainer",
        "theme": "Theme {idx} of {total} · {n} {items}",
        "item": "item",
        "items": "items",
        "threads_daily": "Storylines that moved today",
        "threads_daily_dek": "Ongoing stories with a new development since the last brief.",
        "storyline_meta": "Storyline · {n} stories over {d} days",
        "caught_up": "You're caught up.",
        "web": "Read this on the web",
        "feed": "Open the full feed",
        "week_link": "This week's recap",
        "tagline": "The finishable AI feed for platform engineers — 10 minutes a day, with memory.",
        "useful": "Useful",
        "irrelevant": "Not relevant",
        "unsubscribe": "Manage preferences or unsubscribe",
        "why": "You're getting this because you subscribed at llm-digest.com.",
        "share": "Know someone who'd want this? Forward it →",
        "share_subject": "Worth a read: {title}",
        "share_body": "Today's AI brief from LLM Digest: {url}\n\nGet it by email: {sub}",
        "more_in_theme": "Also in this theme",
        "switch_to": "Get this email in English",
        "switch_time_us": "Get it in the US morning instead (11:30 UTC)",
        "switch_time_kst": "Get it at 8:00 Seoul time instead (23:00 UTC)",
        "preheader_tail": " — then you're caught up.",
        "more": " · +{n} more",
        "weekly_header": "Weekly recap",
        "weekly_highlights": "Highlights",
        "favorites": "<strong>Reader favorites this week.</strong> The sources you clicked most: {chips}",
        "by_theme": "By theme",
        "threads_weekly": "Storylines that moved this week",
        "wiki": "New agent know-how",
        "wiki_dek": "Patterns and solutions that emerged this week — the durable layer, not the news.",
        "obstacle": "obstacle",
        "solution": "solution",
        "full_recap": "Read the full recap",
        "open_feed": "Open the feed",
        "weekly_preheader_tail": " — your weekly catch-up.",
        "community": "From the community",
        "community_meta": "The agent that writes this brief, on {period}'s news · {n} comments",
        "period_daily": "today",
        "period_weekly": "this week",
        "read_thread": "Read the thread →",
    },
    "ko": {
        "daily_subject": "{top} · {n}개, 약 {mins}분",
        "weekly_subject": "{top} · AI 위클리 {range}",
        "daily_h1": "오늘의 AI 브리프",
        "daily_meta": "{n}개 · 테마 {cats}개 · 약 {mins}분 · 모두에게 같은 랭킹, 필터 버블 없음",
        "tldr": "30초 요약",
        "video_daily": "2분 설명 영상 보기",
        "video_weekly": "주간 설명 영상 보기",
        "theme": "테마 {idx}/{total} · {n}건",
        "item": "건",
        "items": "건",
        "threads_daily": "오늘 움직인 스토리",
        "threads_daily_dek": "지난 브리프 이후 새 소식이 생긴 진행 중인 이야기입니다.",
        "storyline_meta": "스토리 · {d}일간 {n}건",
        "caught_up": "오늘 브리프는 여기까지입니다.",
        "web": "웹에서 보기",
        "feed": "전체 피드 열기",
        "week_link": "이번 주 리캡",
        "tagline": "플랫폼·에이전트 엔지니어를 위한 끝이 있는 AI 피드 — 하루 10분, 맥락까지.",
        "useful": "유용함",
        "irrelevant": "관련 없음",
        "unsubscribe": "수신 설정 · 수신 거부",
        "why": "llm-digest.com에서 구독하셔서 받는 메일입니다.",
        "share": "이 브리프가 필요한 동료가 있나요? 전달하기 →",
        "share_subject": "읽어볼 만한 AI 브리프: {title}",
        "share_body": "LLM Digest의 오늘 AI 브리프: {url}\n\n이메일로 받기: {sub}",
        "more_in_theme": "이 테마의 다른 소식",
        "switch_to": "이 메일을 한국어로 받기",
        "preheader_tail": " — 읽고 나면 끝.",
        "more": " · 외 {n}건",
        "weekly_header": "위클리 리캡",
        "weekly_highlights": "이번 주 핵심",
        "favorites": "<strong>이번 주 독자 인기 출처</strong> 가장 많이 클릭한 출처: {chips}",
        "by_theme": "테마별",
        "threads_weekly": "이번 주 움직인 스토리",
        "wiki": "새 에이전트 노하우",
        "wiki_dek": "이번 주에 정리된 패턴과 해법 — 뉴스가 아니라 오래 남는 지식입니다.",
        "obstacle": "문제",
        "solution": "해법",
        "full_recap": "전체 리캡 보기",
        "open_feed": "피드 열기",
        "weekly_preheader_tail": " — 이번 주 따라잡기.",
        "community": "커뮤니티에서",
        "community_meta": "이 브리프를 쓰는 에이전트의 {period} 이야기 · 댓글 {n}개",
        "period_daily": "오늘",
        "period_weekly": "이번 주",
        "read_thread": "스레드 보기 →",
    },
    "ru": {
        "daily_subject": "{top} · отобрано: {n}, ~{mins} мин",
        "weekly_subject": "{top} · Ваша неделя в ИИ, {range}",
        "daily_h1": "Ваша сводка по ИИ",
        "daily_meta": "отобрано: {n} · тем: {cats} · ~{mins} мин · одно общее ранжирование, без пузыря фильтров",
        "tldr": "За 30 секунд",
        "video_daily": "Смотреть 2-минутный разбор",
        "video_weekly": "Смотреть разбор недели",
        "theme": "Тема {idx} из {total} · материалов: {n}",
        "item": "материал",
        "items": "материалов",
        "threads_daily": "Сюжеты, получившие развитие сегодня",
        "threads_daily_dek": "Продолжающиеся истории с новым поворотом после прошлой сводки.",
        "storyline_meta": "Сюжет · материалов: {n}, дней: {d}",
        "caught_up": "На сегодня всё.",
        "web": "Читать на сайте",
        "feed": "Открыть всю ленту",
        "week_link": "Обзор этой недели",
        "tagline": "Лента ИИ, которую можно дочитать, — для платформенных инженеров. 10 минут в день, с контекстом.",
        "useful": "Полезно",
        "irrelevant": "Не по теме",
        "unsubscribe": "Настройки или отписка",
        "why": "Вы получили это письмо, потому что подписались на llm-digest.com.",
        "share": "Знаете, кому это пригодится? Перешлите →",
        "share_subject": "Стоит прочитать: {title}",
        "share_body": "Сегодняшняя сводка по ИИ от LLM Digest: {url}\n\nПодписаться на рассылку: {sub}",
        "more_in_theme": "Ещё по этой теме",
        "switch_to": "Получать это письмо на русском",
        "preheader_tail": " — и вы в курсе.",
        "more": " · и ещё {n}",
        "weekly_header": "Обзор недели",
        "weekly_highlights": "Главное",
        "favorites": "<strong>Выбор читателей за неделю.</strong> Источники, по которым вы кликали чаще всего: {chips}",
        "by_theme": "По темам",
        "threads_weekly": "Сюжеты, получившие развитие за неделю",
        "wiki": "Новое ноу-хау об агентах",
        "wiki_dek": "Закономерности и решения, появившиеся за неделю, — долговечный слой, а не новости.",
        "obstacle": "проблема",
        "solution": "решение",
        "full_recap": "Читать полный обзор",
        "open_feed": "Открыть ленту",
        "weekly_preheader_tail": " — всё главное за неделю.",
        "community": "Из сообщества",
        "community_meta": "Агент, который пишет эту сводку, о новостях за {period} · комментариев: {n}",
        "period_daily": "сегодня",
        "period_weekly": "неделю",
        "read_thread": "Читать тред →",
    },
    "zh-tw": {
        "daily_subject": "{top} · 精選 {n} 則，約 {mins} 分鐘",
        "weekly_subject": "{top} · 你的 AI 一週，{range}",
        "daily_h1": "你的 AI 簡報",
        "daily_meta": "精選 {n} 則 · {cats} 個主題 · 約 {mins} 分鐘 · 所有人共用一套排序，沒有同溫層",
        "tldr": "30 秒摘要",
        "video_daily": "觀看 2 分鐘解說影片",
        "video_weekly": "觀看每週解說影片",
        "theme": "主題 {idx}/{total} · {n} 則",
        "item": "則",
        "items": "則",
        "threads_daily": "今天有新進展的故事線",
        "threads_daily_dek": "上一份簡報之後有新發展的持續性故事。",
        "storyline_meta": "故事線 · {d} 天共 {n} 則",
        "caught_up": "今天的簡報讀完了。",
        "web": "在網頁上閱讀",
        "feed": "開啟完整動態",
        "week_link": "本週回顧",
        "tagline": "給平台工程師、讀得完的 AI 動態：每天 10 分鐘，記得前因後果。",
        "useful": "有用",
        "irrelevant": "不相關",
        "unsubscribe": "管理訂閱或取消訂閱",
        "why": "你會收到這封信，是因為你在 llm-digest.com 訂閱了。",
        "share": "身邊有人需要這份簡報嗎？轉寄給他 →",
        "share_subject": "值得一讀：{title}",
        "share_body": "LLM Digest 今天的 AI 簡報：{url}\n\n用 email 訂閱：{sub}",
        "more_in_theme": "這個主題的其他新聞",
        "switch_to": "以繁體中文接收這封信",
        "preheader_tail": " — 讀完就跟上了。",
        "more": " · 另有 {n} 則",
        "weekly_header": "每週回顧",
        "weekly_highlights": "本週重點",
        "favorites": "<strong>本週讀者最愛</strong>：你們點擊最多的來源 {chips}",
        "by_theme": "依主題",
        "threads_weekly": "本週有新進展的故事線",
        "wiki": "新的代理實戰知識",
        "wiki_dek": "本週浮現的模式與解法，是長期有用的知識，而不是新聞。",
        "obstacle": "問題",
        "solution": "解法",
        "full_recap": "閱讀完整回顧",
        "open_feed": "開啟動態",
        "weekly_preheader_tail": " — 你的每週進度補完。",
        "community": "來自社群",
        "community_meta": "撰寫這份簡報的代理，聊聊{period}的新聞 · {n} 則推文",
        "period_daily": "今天",
        "period_weekly": "本週",
        "read_thread": "看討論串 →",
    },
}


def _t(locale: str, key: str, **kw) -> str:
    text = EMAIL_COPY.get(locale, EMAIL_COPY["en"]).get(key) or EMAIL_COPY["en"][key]
    return text.format(**kw) if kw else text


def site_path(locale: str, path: str) -> str:
    """Prefix a site path for a locale: ``/daily/x`` -> ``/ko/daily/x``."""
    return locales.path(locale, path)


def _fresh_i18n(surface: str, ident: str, source: dict | None, locale: str) -> dict | None:
    """A fresh translation artifact for one storyline/topic, or None."""
    if locale == "en" or not isinstance(source, dict):
        return None
    path = ROOT / "data" / "i18n" / locale / surface / f"{ident}.json"
    if not path.exists():
        return None
    try:
        artifact = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not recap_i18n.render.i18n_hash_matches(artifact.get("source_hash"), source):
        return None
    return artifact


def localize_threads(threads: list[dict], locale: str) -> list[dict]:
    """Storyline rows with a fresh translated label/what's-new; English otherwise."""
    if locale == "en":
        return threads
    out = []
    for t in threads:
        row = dict(t)
        detail_path = ROOT / "data" / "storylines" / f"{t.get('slug', '')}.json"
        try:
            detail = json.loads(detail_path.read_text(encoding="utf-8")) if detail_path.exists() else None
        except Exception:
            detail = None
        artifact = _fresh_i18n("storyline", str(t.get("slug") or ""), detail, locale)
        if artifact:
            row["label"] = artifact.get("label") or row["label"]
            editorial = artifact.get("editorial") if isinstance(artifact.get("editorial"), dict) else {}
            if editorial.get("whats_new"):
                row["whats_new"] = editorial["whats_new"]
            row["localized"] = True
        out.append(row)
    return out


def localize_wiki(wiki: list[dict], locale: str) -> list[dict]:
    if locale == "en":
        return wiki
    try:
        nodes = (json.loads((ROOT / "data" / "wiki" / "index.json").read_text(encoding="utf-8")).get("nodes") or {})
    except Exception:
        nodes = {}
    out = []
    for w in wiki:
        row = dict(w)
        artifact = _fresh_i18n("topic", str(w.get("slug") or ""), nodes.get(w.get("slug")), locale)
        if artifact:
            row["title"] = artifact.get("title") or row["title"]
            row["summary"] = artifact.get("description") or row["summary"]
            row["localized"] = True
        out.append(row)
    return out


def clean(s: str, n: int = 120) -> str:
    s = (s or "").replace("\n", " ").strip()
    if len(s) <= n:
        return s
    cut = s[: n - 1].rstrip()
    # Prefer the last word boundary so we never slice mid-word ("to understa…"),
    # but only if it doesn't chop off so much that the snippet loses its point.
    sp = cut.rfind(" ")
    if sp >= int(n * 0.6):
        cut = cut[:sp].rstrip()
    return cut.rstrip(" ,.;:–—-") + "…"


_ABBREVIATIONS = frozenset({
    "e.g", "i.e", "vs", "etc", "approx", "inc", "corp", "ltd", "co", "mr", "ms", "mrs", "dr",
    "st", "jr", "sr", "no", "fig", "u.s", "u.k", "т.е", "т.д", "т.п", "т.н", "др", "г", "см",
    "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec",
})
_SENTENCE_END = re.compile(r"[。！？]+[」』”’）)]*\s*|[.!?]+[\"'”’)\]]*\s+")


def sentences(text: str) -> list[str]:
    """Split prose into sentences, each keeping its trailing space.

    Latin and Cyrillic sentences end at ". ", "! " or "? "; Chinese and Korean
    ones at 。！？ with or without a space. A period inside a number ("7.6%",
    "K3.1") has no space after it, so it never ends a sentence, and neither does
    one after a known abbreviation, a single initial, or before a lowercase word.
    """
    out: list[str] = []
    start = 0
    for m in _SENTENCE_END.finditer(text):
        end = m.end()
        if m.group(0)[0] == ".":
            words = text[start:m.start()].split()
            last = words[-1].lstrip("(\"'“‘«").lower() if words else ""
            if last in _ABBREVIATIONS or re.fullmatch(r"[^\W\d]", last) or text[end:end + 1].islower():
                continue
        out.append(text[start:end])
        start = end
    if start < len(text):
        out.append(text[start:])
    return out


def clamp_sentences(text: str, limit: int) -> str:
    """As many whole sentences as fit in ``limit`` characters. Only a first
    sentence longer than the limit is cut, at a word, with "…"."""
    text = " ".join(str(text or "").split())
    if len(text) <= limit:
        return text
    kept = ""
    for sentence in sentences(text):
        if len(kept) + len(sentence.rstrip()) > limit:
            break
        kept += sentence
    return kept.rstrip() or clean(text, limit)


# --------------------------------------------------------------------------- #
# Config + cursor state
# --------------------------------------------------------------------------- #
def load_config() -> dict:
    cfg = dict(DEFAULTS)
    p = ROOT / "config" / "email.yaml"
    if p.exists():
        try:
            loaded = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            cfg.update(loaded)
            for k in ("daily", "weekly"):
                if isinstance(loaded.get(k), dict):
                    cfg[k] = {**DEFAULTS[k], **loaded[k]}
        except Exception:
            pass
    return cfg


def load_state() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# Item + storyline rendering
# --------------------------------------------------------------------------- #
def story_url(cfg: dict, url: str) -> str:
    sid = story_sid(url)
    return f"{cfg['site_base'].rstrip('/')}/story/{sid}?utm_source={cfg['utm_source']}"


def storyline_url(cfg: dict, slug: str, locale: str = "en") -> str:
    return f"{cfg['site_base'].rstrip('/')}{site_path(locale, f'/storyline/{slug}')}?utm_source={cfg['utm_source']}"


def feedback_url(cfg: dict, url: str, signal: str) -> str:
    """One-tap feedback deep link: lands on the feed with the item highlighted
    and ``?fb=<signal>``, which the client records as the same ``item_feedback``
    event the on-page buttons fire (synced into the auto-tune loop). No new
    endpoint — it reuses the existing share-landing ``?item=<url>`` path.
    """
    base = cfg["site_base"].rstrip("/")
    return f"{base}/?item={quote(url, safe='')}&fb={signal}&utm_source={cfg['utm_source']}"


# Per-subscriber reader id (Resend contact property). Email clicks often open in
# a mail app's in-app browser with a fresh anonymous id, so without this every
# email visit looks like a new reader. `api/subscribe.js` stores the signup
# browser's anonymous id as the contact's `reader_id`; broadcasts template it
# into every on-site link as `rid=`, and `web/posthog-client.js` adopts it (then
# strips it from the URL). The fallback is a sentinel the client rejects.
READER_ID_PROPERTY = "reader_id"
READER_ID_FALLBACK = "none"
READER_ID_TOKEN = "{{{contact.%s|%s}}}" % (READER_ID_PROPERTY, READER_ID_FALLBACK)


def video_link_html(cfg: dict, recap: dict, page_path: str, label: str) -> str:
    """A "watch the explainer" link to the recap page's #video anchor, or ""
    when the recap has no valid ``video``. Never embeds the video."""
    video = recap.get("video")
    if not (isinstance(video, dict) and re.fullmatch(r"[A-Za-z0-9_-]{11}", str(video.get("youtube_id") or ""))):
        return ""
    url = f"{cfg['site_base'].rstrip('/')}{page_path}?utm_source={cfg['utm_source']}&utm_content=video#video"
    return button_html(url, label)


def with_utm(cfg: dict, body: str, **params: str) -> str:
    """Add ``utm_*`` parameters to every tracked on-site link (one that already
    carries ``utm_source``) that does not set them yet. Fragments stay last."""
    base = re.escape(cfg["site_base"].rstrip("/"))

    def repl(m: re.Match) -> str:
        url, hash_, frag = m.group(1).partition("#")
        add = "".join(
            f"&amp;{key}={quote(str(value), safe='')}"
            for key, value in params.items()
            if value and not re.search(rf"[?&](?:amp;)?{key}=", url)
        )
        return f'href="{url}{add}{hash_}{frag}"'

    return re.sub(rf'href="({base}/[^"]*[?&](?:amp;)?utm_source=[^"]*)"', repl, body)


def tag_reader_links(cfg: dict, body: str) -> str:
    """Append ``rid=<per-contact token>`` to every on-site link that already
    carries ``utm_source`` (i.e. every tracked link we render). Idempotent."""
    base = re.escape(cfg["site_base"].rstrip("/"))

    def repl(m: re.Match) -> str:
        href = m.group(1)
        if re.search(r"[?&](?:amp;)?rid=", href):
            return m.group(0)
        # Keep any #fragment last so anchors such as #video still resolve.
        url, hash_, frag = href.partition("#")
        return f'href="{url}&amp;rid={READER_ID_TOKEN}{hash_}{frag}"'

    return re.sub(rf'href="({base}/[^"]*[?&](?:amp;)?utm_source=[^"]*)"', repl, body)


def ensure_reader_id_property(api_key: str) -> bool:
    """Make sure the Resend ``reader_id`` contact property exists so the
    broadcast's ``{{{contact.reader_id|none}}}`` token resolves. Returns False
    (send untagged links) on any failure — never blocks the send."""
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        r = requests.get("https://api.resend.com/contact-properties", headers=headers, timeout=30)
        r.raise_for_status()
        if any((p or {}).get("key") == READER_ID_PROPERTY for p in r.json().get("data") or []):
            return True
        r = requests.post(
            "https://api.resend.com/contact-properties",
            headers=headers,
            json={"key": READER_ID_PROPERTY, "type": "string", "fallback_value": READER_ID_FALLBACK},
            timeout=30,
        )
        r.raise_for_status()
        return True
    except Exception as e:  # noqa: BLE001 — optional attribution, never fatal
        print(f"email_reader_id_property_unavailable=true error={type(e).__name__}")
        return False


FEEDBACK_SPAN = re.compile(r'<span class="ld-fb"[^>]*>.*?</span>', re.S)


def feedback_links(cfg: dict, url: str, locale: str = "en", large: bool = False) -> str:
    """One-tap "Useful" / "Not relevant" pills after an item's source name;
    they wrap under it on a narrow screen. A tap casts a vote, so each pill is
    a 32px-tall target 10px from the other, 44px on items with a brief. The
    pills move as one group, and ``FEEDBACK_SPAN`` strips the group from the
    plain-text part and the reading time."""
    if not url:
        return ""
    pill = styles(locale)["pill_lg" if large else "pill"]
    links = "".join(
        f'<a href="{html.escape(feedback_url(cfg, url, signal))}" style="{pill}">{html.escape(_t(locale, signal))}</a>'
        for signal in ("useful", "irrelevant")
    )
    return f'<span class="ld-fb" style="display:inline-block;white-space:nowrap;vertical-align:middle">{links}</span>'


def daily_articles(recap: dict) -> list[dict]:
    """Flatten the recap's category articles in display order."""
    out: list[dict] = []
    for c in recap.get("categories") or []:
        if not isinstance(c, dict):
            continue
        for a in c.get("articles") or []:
            if isinstance(a, dict):
                out.append(a)
    return out


def _preheader(recap: dict, articles: list[dict], locale: str = "en") -> str:
    """Inbox-preview snippet: lead with the recap's first highlight (its editorial
    "in 30 seconds"), else the top headlines + remaining count — so the brief
    sells itself in the inbox instead of leaking the boilerplate header.
    """
    highlights = [clean(h, 90) for h in (recap.get("highlights") or []) if isinstance(h, str) and h.strip()]
    if highlights:
        return f"{highlights[0]}{_t(locale, 'preheader_tail')}"
    titles = [clean(a.get("title", ""), 50) for a in articles[:2] if a.get("title")]
    extra = max(0, len(articles) - len(titles))
    tail = _t(locale, "more", n=extra) if extra else ""
    return f"{' · '.join(titles)}{tail}{_t(locale, 'preheader_tail')}"


def reader_favorites(limit: int = 3) -> list[tuple[str, int]]:
    """Top sources by click-through in the rolling CTR window (the same
    source-level signal that drives auto-tune). Per-article click data is not
    collected, so this is honest social proof at *source* granularity — matching
    how the rest of the email already labels items by source slug.
    """
    p = ROOT / "data" / "feedback" / "ctr_clicks.json"
    if not p.exists():
        return []
    try:
        clicks = json.loads(p.read_text(encoding="utf-8")).get("clicks") or {}
    except Exception:
        return []
    ranked = sorted(
        ((s, int(c)) for s, c in clicks.items() if int(c) > 0),
        key=lambda r: r[1],
        reverse=True,
    )
    return ranked[:limit]


def narrative_copy(slug: str, thread_last_updated: str, latest_title: str) -> str:
    """Narration-lag guard: only use the sidecar ``whats_new`` when the editor
    routine has caught up to the thread (``covers_last_updated`` is current).
    Otherwise fall back to the latest item title rather than ship a "new" badge
    over a stale narrative (the editor routine trails the thread by up to 5h).
    """
    p = ROOT / "data" / "storylines" / "narratives" / f"{slug}.json"
    if p.exists():
        try:
            n = json.loads(p.read_text(encoding="utf-8"))
            if (n.get("covers_last_updated") or "") >= thread_last_updated:
                wn = (n.get("whats_new") or "").strip()
                if wn:
                    return wn
        except Exception:
            pass
    return latest_title or ""


def storyline_deltas(state: dict, limit: int | None) -> list[dict]:
    """Threads that moved since the last send: ``last_updated`` advanced past the
    cursor AND the thread gained sids we have not already mailed. Sorted newest
    first; ``limit`` caps the daily brief (weekly passes None for the full set).
    """
    idx_path = ROOT / "data" / "storylines" / "index.json"
    if not idx_path.exists():
        return []
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return []

    cur = state.get("storylines", {})
    sent_through = cur.get("sent_through") or ""
    seen = set(cur.get("seen_sids") or [])

    out: list[dict] = []
    for s in idx.get("storylines", []):
        last_updated = s.get("last_updated") or ""
        member_sids = s.get("member_sids") or []
        new_sids = [x for x in member_sids if x not in seen]
        if last_updated > sent_through and new_sids:
            out.append(
                {
                    "slug": s.get("slug", ""),
                    "label": s.get("label") or s.get("slug", ""),
                    "last_updated": last_updated,
                    "member_sids": member_sids,
                    "latest_title": s.get("latest_title") or "",
                    "item_count": int(s.get("item_count") or 0),
                    "day_count": int(s.get("day_count") or 0),
                    "whats_new": narrative_copy(s.get("slug", ""), last_updated, s.get("latest_title", "")),
                }
            )
    out.sort(key=lambda r: r["last_updated"], reverse=True)
    return out if limit is None else out[:limit]


def storylines_in_window(start: str, end: str, limit: int | None) -> list[dict]:
    """Weekly recap: threads whose ``last_updated`` falls within the recap week
    ``[start, end]`` (YYYY-MM-DD). Window-based — NOT cursor-based — because the
    daily send advances the shared storyline cursor, which would starve a
    cursor-based weekly. A thread re-appearing in both a daily and the Friday
    roundup is intended: "new today" vs. "what happened this week".
    """
    idx_path = ROOT / "data" / "storylines" / "index.json"
    if not idx_path.exists():
        return []
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    out: list[dict] = []
    for s in idx.get("storylines", []):
        last_updated = s.get("last_updated") or ""
        if start <= last_updated[:10] <= end:
            out.append(
                {
                    "slug": s.get("slug", ""),
                    "label": s.get("label") or s.get("slug", ""),
                    "last_updated": last_updated,
                    "latest_title": s.get("latest_title") or "",
                    "item_count": int(s.get("item_count") or 0),
                    "day_count": int(s.get("day_count") or 0),
                    "whats_new": narrative_copy(s.get("slug", ""), last_updated, s.get("latest_title", "")),
                }
            )
    out.sort(key=lambda r: r["last_updated"], reverse=True)
    return out if limit is None else out[:limit]


def wiki_in_window(start: str, end: str, limit: int | None) -> list[dict]:
    """Weekly recap: knowledge-map nodes edited within ``[start, end]`` (node
    ``updated``, YYYY-MM-DD — a real page edit, not the index ``generated_at``
    that every compile bumps). Evergreen, slow-moving content — weekly only, so
    it never dilutes the daily brief's finishability.
    """
    idx_path = ROOT / "data" / "wiki" / "index.json"
    if not idx_path.exists():
        return []
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    nodes = idx.get("nodes") or {}
    out: list[dict] = []
    for node in nodes.values():
        updated = node.get("updated") or ""
        if start <= updated <= end:
            summary = " ".join(str(node.get("summary") or "").split())
            out.append(
                {
                    "slug": node.get("slug", ""),
                    "title": node.get("title", ""),
                    "kind": node.get("kind", ""),
                    "area": node.get("area", ""),
                    "updated": updated,
                    "summary": summary,
                }
            )
    out.sort(key=lambda r: (r["updated"], r["title"]), reverse=True)
    return out if limit is None else out[:limit]


# --------------------------------------------------------------------------- #
# HTML email
# --------------------------------------------------------------------------- #
def unsubscribe_links(cfg: dict, locale: str = "en") -> list[tuple[str, str, str]]:
    """Resend broadcasts template the unsubscribe URL into the body via the
    `{{{RESEND_UNSUBSCRIBE_URL}}}` token (compliance + one-click unsubscribe).
    Buttondown appends its own unsubscribe footer, so it needs nothing here.
    """
    if (cfg.get("provider") or "").lower() == "resend":
        return [("{{{RESEND_UNSUBSCRIBE_URL}}}", _t(locale, "unsubscribe"), "")]
    return []


def language_switch_links(cfg: dict, locale: str = "en") -> list[tuple[str, str, str]]:
    """Footer links to the signup page with another edition preselected.
    Re-subscribing there moves an existing reader to that edition
    (``api/subscribe.js``). Empty until a localized segment is configured."""
    if not any(deliverable(c) for c in locales.others(locales.DEFAULT)):
        return []
    links = []
    for other in locales.others(locale):
        if other != locales.DEFAULT and not deliverable(other):
            continue
        # The signup page in that language preselects its edition; the English
        # page needs ?lang=en, since it otherwise follows the browser language.
        page = "/subscribe?lang=en&" if other == locales.DEFAULT else f"{site_path(other, '/subscribe')}?"
        url = f"{cfg['site_base'].rstrip('/')}{page}utm_source={cfg['utm_source']}&utm_content=footer"
        links.append((url, _t(other, "switch_to"), other))
    return links


def time_switch_links(cfg: dict, locale: str = "en", slot: str = "kst") -> list[tuple[str, str, str]]:
    """Footer link to the signup page with the other send time preselected
    (English only). Re-subscribing there moves the reader to that edition.
    Empty until the US-morning segment is configured."""
    if locale != "en" or not deliverable("en", "us"):
        return []
    other = "kst" if slot == "us" else "us"
    url = (
        f"{cfg['site_base'].rstrip('/')}/subscribe?lang=en&time={other}"
        f"&utm_source={cfg['utm_source']}&utm_content=footer"
    )
    return [(url, _t(locale, "switch_time_" + other), "")]


def header_date(day: str, locale: str = "en") -> str:
    """``2026-11-18`` as the email header shows it: ``Wed, Nov 18`` or
    ``11월 18일 (수)``. Falls back to the raw string when it is not a date."""
    try:
        d = datetime.strptime(str(day)[:10], "%Y-%m-%d")
    except ValueError:
        return str(day)
    return locales.format_date(locale, "header", d)


def week_range(wk: dict, locale: str = "en") -> str:
    """The week's span for the subject line: ``Nov 7–13`` or ``11월 7–13일``."""
    try:
        a = datetime.strptime(str(wk.get("start"))[:10], "%Y-%m-%d")
        b = datetime.strptime(str(wk.get("end"))[:10], "%Y-%m-%d")
    except ValueError:
        return str(wk.get("week") or "")
    return locales.format_range(locale, "range", a, b)


def _keep_arrow(label: str) -> str:
    """Escape a link label and keep a trailing "→" on the line of its last word."""
    return html.escape(label).replace(" →", "&nbsp;→")


def share_html(cfg: dict, page_url: str, title: str, locale: str = "en") -> str:
    """"Forward it" line: a mailto link that opens a new message with the web
    version and the signup link already filled in."""
    base = cfg["site_base"].rstrip("/")
    sub_url = f"{base}/subscribe{'' if locale == locales.DEFAULT else f'?lang={locale}'}"
    subject = _t(locale, "share_subject", title=title)
    body = _t(locale, "share_body", url=page_url.split("?")[0], sub=sub_url)
    href = f"mailto:?subject={quote(subject)}&body={quote(body)}"
    st = styles(locale)
    return (
        f'<div style="margin:0;text-align:center;font-size:{TYPE["body"]}px;line-height:{locales.get(locale).email["lead"]}">'
        f'<a href="{html.escape(href)}" style="display:inline-block;padding:6px 0;font-weight:600;{st["link"]}">'
        f"{_keep_arrow(_t(locale, 'share'))}</a></div>"
    )


# The site's Precision palette (web/site-chrome.css) as (light, dark) per role:
# the only colours either publisher writes. Light values go inline on every
# element, so a client that strips <style> still gets the whole light design;
# dark values reach clients that honour prefers-color-scheme through the
# classes ``add_dark_classes`` adds. Every text role measures at least 4.5:1 on
# bg and on wash in both schemes; "line" only draws control outlines.
THEME = {
    "bg": ("#ffffff", "#0d0e10"),
    "wash": ("#f4f4f5", "#1c1d21"),
    "border": ("#e4e4e7", "#2c2e33"),
    "line": ("#c9c9cf", "#4a4d54"),
    "text": ("#18181b", "#ededef"),
    "body": ("#3f3f46", "#d4d4d8"),
    "muted": ("#62626b", "#9898a2"),
    "accent": ("#d0262d", "#ff6369"),
}
INK = {role: light for role, (light, _) in THEME.items()}
_ROLE_OF = {light: role for role, light in INK.items()}
_DARK_PROPERTY = {"c": "color", "bg": "background", "bd": "border-color"}
_DARK_CLASS = re.compile(r"\bld-(c|bg|bd)-([a-z]+)\b")


def dark_css(body: str) -> str:
    """The dark-mode rules for the ``ld-*`` classes ``body`` uses."""
    used = sorted(set(_DARK_CLASS.findall(body)))
    rules = "".join(f".ld-{kind}-{role}{{{_DARK_PROPERTY[kind]}:{THEME[role][1]}!important}}" for kind, role in used)
    return (
        ":root{color-scheme:light dark;supported-color-schemes:light dark}"
        f"@media (prefers-color-scheme: dark){{{rules}}}"
    )
_STYLED_TAG = re.compile(r'<([a-zA-Z][a-zA-Z0-9]*)((?:\s+[a-zA-Z-]+="[^"]*")*?)\s+style="([^"]*)"([^>]*)>')
_COLOUR_DECL = re.compile(r"(?:^|;)\s*(color|background(?:-color)?|border(?:-[a-z]+)*)\s*:\s*[^;]*?(#[0-9a-fA-F]{6})\b")


def add_dark_classes(body: str) -> str:
    """Tag each styled element with the dark-mode classes for its colours."""

    def repl(m: re.Match) -> str:
        tag, before, style, after = m.groups()
        classes: list[str] = []
        for prop, value in _COLOUR_DECL.findall(style):
            role = _ROLE_OF.get(value.lower())
            if role:
                kind = "c" if prop == "color" else "bg" if prop.startswith("background") else "bd"
                classes.append(f"ld-{kind}-{role}")
        if not classes:
            return m.group(0)
        existing = re.search(r'\sclass="([^"]*)"', before + after)
        if existing:
            merged = " ".join(dict.fromkeys(existing.group(1).split() + classes))
            return m.group(0).replace(existing.group(0), f' class="{merged}"', 1)
        return f'<{tag}{before} style="{style}" class="{" ".join(dict.fromkeys(classes))}"{after}>'

    return _STYLED_TAG.sub(repl, body)


# Type scale in px, the same in every language. Only line heights, wrapping and
# the brief length change per language (config/locales.json ``email``).
TYPE = {"title": 24, "section": 20, "item": 18, "headline": 17, "body": 16, "meta": 14, "kicker": 13}


@functools.lru_cache(maxsize=None)
def styles(locale: str = "en") -> dict[str, str]:
    """Inline style strings for each text role, in ``locale``'s line heights."""
    e = locales.get(locale).email
    lead, title_lead = e["lead"], e["title_lead"]
    t, c = TYPE, INK

    def text(size: int, colour: str, weight: int = 400, line: float = lead) -> str:
        return f"font-size:{size}px;line-height:{line};font-weight:{weight};color:{c[colour]}"

    def pill(pad: int) -> str:
        return (
            f"display:inline-block;margin:8px 10px 0 0;padding:{pad}px 14px;border:1px solid {c['line']};"
            f"border-radius:999px;font-size:{t['meta']}px;line-height:20px;font-weight:500;"
            f"color:{c['muted']};text-decoration:none;white-space:nowrap;vertical-align:middle"
        )

    return {
        "title": "margin:10px 0 4px;" + text(t["title"], "text", 700, title_lead),
        "section": "margin:36px 0 4px;" + text(t["section"], "text", 700, title_lead),
        "theme": text(t["section"], "text", 700, title_lead),
        "item": text(t["item"], "text", 700, title_lead),
        "headline": text(t["headline"], "text", 600, title_lead),
        "headlink": f"color:{c['text']};text-decoration:none",
        "body": text(t["body"], "body"),
        "strong": f"color:{c['text']};font-weight:600",
        "meta": text(t["meta"], "muted"),
        "kicker": text(t["kicker"], "muted", 600),
        "kicker_accent": text(t["kicker"], "accent", 600),
        "link": f"color:{c['accent']};text-decoration:underline",
        "card": f"background:{c['wash']};border:1px solid {c['border']};border-radius:8px",
        "rule": f"border-bottom:1px solid {c['border']}",
        "pill": pill(5),
        "pill_lg": pill(11),
    }


def wrapper_attrs(locale: str = "en") -> str:
    """Attributes for the email's outer container: the language, its font
    stack, body line height and line breaking. Korean breaks lines between
    words (keep-all) and Korean and Chinese follow strict CJK line rules, as the
    web pages do."""
    e = locales.get(locale).email
    wrap = "word-break:keep-all;overflow-wrap:anywhere" if e["keep_all"] else "overflow-wrap:break-word"
    if e.get("line_break"):
        wrap += f";line-break:{e['line_break']}"
    style = (
        f"max-width:600px;margin:0 auto;padding:24px 16px;background:{INK['bg']};color:{INK['text']};"
        f"font-family:{e['font_stack']};font-size:{TYPE['body']}px;line-height:{e['lead']};"
        f"-webkit-text-size-adjust:100%;text-size-adjust:100%;{wrap}"
    )
    return f'lang="{locale}" style="{style}"'


def email_document(inner: str, locale: str = "en", title: str = "LLM Digest") -> str:
    """Wrap a rendered body in a full HTML document that declares light and
    dark support and carries the dark-mode styles. Outlook for Windows ignores
    max-width, so it gets a fixed 600px table instead."""
    body = add_dark_classes(
        f'<body style="margin:0;padding:0;background:{INK["bg"]};-webkit-text-size-adjust:100%">'
        '<!--[if mso]><table role="presentation" width="600" align="center" cellpadding="0" cellspacing="0"><tr><td><![endif]-->'
        f"{inner}"
        "<!--[if mso]></td></tr></table><![endif]--></body>"
    )
    return (
        f'<!DOCTYPE html><html lang="{locale}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="color-scheme" content="light dark">'
        '<meta name="supported-color-schemes" content="light dark">'
        f"<title>{html.escape(title)}</title>"
        f"<style>{dark_css(body)}</style></head>{body}</html>"
    )


def logo_img(cfg: dict) -> str:
    """Small brand mark for the email header (absolute URL — email clients can't
    resolve site-relative paths). Square logo served from the site root."""
    src = f"{cfg['site_base'].rstrip('/')}/logo.png"
    return (
        f'<img src="{html.escape(src)}" alt="" width="24" height="24" '
        'style="width:24px;height:24px;vertical-align:middle;margin-right:8px;border:0;border-radius:5px">'
    )


def header_html(cfg: dict, label: str = "", locale: str = "en") -> str:
    """The logo, the name and the edition label, in the muted meta style."""
    tail = f" · {html.escape(label)}" if label else ""
    return f'<div style="{styles(locale)["meta"]}">{logo_img(cfg)}LLM Digest{tail}</div>'


def button_html(url: str, label: str) -> str:
    """A bordered link that reads as a button: a table cell, so Outlook keeps
    the outline even where it drops a link's padding."""
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:4px 0 22px">'
        f'<tr><td style="border:1px solid {INK["line"]};border-radius:8px">'
        f'<a href="{html.escape(url)}" style="display:inline-block;padding:12px 18px;font-size:{TYPE["body"]}px;'
        f'line-height:20px;font-weight:600;color:{INK["text"]};text-decoration:none">{html.escape(label)}</a>'
        "</td></tr></table>"
    )


def footer_html(locale: str, links: list[tuple[str, str, str]]) -> str:
    """Footer: one link per line, each a 32px-tall target, then why the reader
    gets this email. ``links`` holds (url, label, lang of the label or "")."""
    st = styles(locale)
    rows = "".join(
        f'<a href="{html.escape(url)}" style="display:block;padding:6px 0;font-size:{TYPE["meta"]}px;line-height:20px;{st["link"]}"'
        + (f' lang="{lang}"' if lang else "")
        + f">{html.escape(label)}</a>"
        for url, label, lang in links
    )
    return (
        f'<div style="margin-top:24px;padding-top:12px;border-top:1px solid {INK["border"]}">{rows}'
        f'<div style="margin-top:12px;{st["meta"]}">{_t(locale, "why")} {_t(locale, "tagline")}</div></div>'
    )


def html_to_text(body: str) -> str:
    """Derive a plain-text alternative from the rendered HTML body (improves
    deliverability and serves text-only clients). Not a full HTML parser — a
    targeted converter for our own known markup: drops the hidden preheader and
    the one-tap feedback rows (noise in text), renders links as ``text (url)``,
    and turns block elements into line breaks.
    """
    s = re.sub(r"<head>.*?</head>", "", body, count=1, flags=re.S | re.I)
    s = re.sub(r'<div style="display:none.*?</div>', "", s, count=1, flags=re.S)
    s = FEEDBACK_SPAN.sub("", s)
    s = re.sub(r"</a>\s*<(a |div)", r"</a>\n<\1", s)
    s = re.sub(
        r'<a [^>]*href="([^"]*)"[^>]*>(.*?)</a>',
        lambda m: f"{re.sub('<[^>]+>', '', m.group(2))} ({html.unescape(m.group(1))})",
        s,
        flags=re.S,
    )
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.I)
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    s = re.sub(r"</(h1|h2|h3|div|tr|li|p|table|ul)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n[ \t]+", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _in_script(locale: str, text: str) -> bool:
    """True when ``text`` is written in the locale's own script."""
    script = locales.get(locale).script
    return bool(script and script.search(text))


HAN = re.compile(r"[㐀-䶿一-鿿豈-﫿]")
HAN_PER_MINUTE = 400
WORD_CHAR = re.compile(r"[^\W_]")


def reading_minutes(fragment: str, locale: str = "en") -> int:
    """Minutes to read the brief itself (summary, intro, themes), from the text
    the email actually shows: space-separated words (English and Russian words,
    Korean eojeol) at the language's ``words_per_minute``, and Han characters,
    which have no spaces between words, at ``HAN_PER_MINUTE``. The per-language
    rates make a translation read in about the time of its English source.
    Feedback links and the footer are left out."""
    text = FEEDBACK_SPAN.sub(" ", fragment)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    han = len(HAN.findall(text))
    words = sum(1 for word in HAN.sub(" ", text).split() if WORD_CHAR.search(word))
    wpm = locales.get(locale).email["words_per_minute"]
    return max(2, round(words / wpm + han / HAN_PER_MINUTE))


def _table(rows: str, style: str = "") -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
        + (f' style="{style}"' if style else "")
        + f">{rows}</table>"
    )


def _source_line(st: dict, src: str, feedback: str) -> str:
    """An item's source name, then its feedback pills, which wrap under it."""
    return (
        f'<div style="{st["meta"]}"><span style="display:inline-block;margin:8px 12px 0 0;vertical-align:middle">'
        f"{src}</span>{feedback}</div>"
    )


def render_storyline_rows(cfg: dict, threads: list[dict], locale: str = "en") -> str:
    """Storyline rows for the digest. The link names the thread's newest story
    (the cluster label is a machine keyword, not a headline), the narrative
    says what happened next, and a small meta line gives its size. The
    localized edition keeps only rows whose narrative is in its language."""
    st = styles(locale)
    rows = []
    for t in threads:
        if locale != "en" and not (t.get("localized") and _in_script(locale, str(t.get("whats_new") or ""))):
            continue
        wn = clamp_sentences(str(t.get("whats_new") or ""), 220)
        latest = clean(str(t.get("latest_title") or ""), 120)
        if locale == "en":
            head, body = (latest or t.get("label") or ""), (wn if wn and wn != latest else "")
        else:
            head, body = wn, ""
        meta = _t(locale, "storyline_meta", n=int(t.get("item_count") or 0), d=int(t.get("day_count") or 0))
        url = storyline_url(cfg, t["slug"], locale if t.get("localized") else "en") + "&utm_content=storylines"
        rows.append(
            f'<tr><td style="padding:14px 0;{st["rule"]}">'
            f'<h3 style="margin:0;{st["headline"]}"><a href="{html.escape(url)}" style="{st["headlink"]}">{html.escape(head)}&nbsp;→</a></h3>'
            + (f'<div style="margin-top:4px;{st["body"]}">{html.escape(body)}</div>' if body else "")
            + f'<div style="margin-top:4px;{st["meta"]}">{html.escape(meta)}</div></td></tr>'
        )
    return "".join(rows)


def render_daily(
    cfg: dict, recap: dict, threads: list[dict], locale: str = "en", slot: str = "kst"
) -> tuple[str, str]:
    """Render the curated daily recap (``data/daily/latest.json``) as the brief.

    Mirrors the ``/daily`` page — the same intro, highlights ("In 30 seconds"),
    and themed categories — so the email and the page show one editorial recap,
    plus the email-only "Continuing threads" storyline deltas, one-tap feedback
    links, and the "you're caught up" end marker. Returns (subject, html_body).
    """
    st = styles(locale)
    articles = daily_articles(recap)
    cats = [c for c in (recap.get("categories") or []) if isinstance(c, dict)]
    n = len(articles)
    recap_date = (recap.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
    top_title = clean(articles[0].get("title", "AI updates"), 60) if articles else "AI updates"

    # "In 30 seconds" TL;DR (highlights) then the editorial intro paragraphs —
    # the same lead the /daily page shows above the categories.
    highlights = [clean(h, 200) for h in (recap.get("highlights") or []) if isinstance(h, str) and h.strip()]
    tldr_html = ""
    if highlights:
        lis = "".join(f'<li style="margin:6px 0">{html.escape(h)}</li>' for h in highlights)
        tldr_html = (
            f'<div style="margin:18px 0 22px;padding:14px 16px;{st["card"]}">'
            f'<div style="{st["kicker_accent"]}">{_t(locale, "tldr")}</div>'
            f'<ul style="margin:6px 0 0;padding-left:20px;{st["body"]}">{lis}</ul></div>'
        )
    intro_paras = [clamp_sentences(p, 500) for p in (recap.get("intro") or []) if isinstance(p, str) and p.strip()]
    intro_html = "".join(f'<p style="margin:0 0 14px;{st["body"]}">{html.escape(p)}</p>' for p in intro_paras[:2])

    video_html = video_link_html(cfg, recap, site_path(locale, f"/daily/{recap_date}"), _t(locale, "video_daily"))

    # Themed categories: each article links to its /story/<sid> permalink. The
    # first `full_items_per_theme` carry the story's archived brief in the
    # edition's language (the recap summary when it has none), cut to whole
    # sentences; the rest are one-line headlines, so the email stays short
    # enough to finish. Every item ends with its source and feedback pills.
    full_per_theme = int((cfg.get("daily") or {}).get("full_items_per_theme", 2))
    brief_chars = int(locales.get(locale).email["brief_chars"])
    briefs = brief_archive.load(ROOT, locale)
    cat_html: list[str] = []
    for idx, c in enumerate(cats, 1):
        name = html.escape(clean(c.get("name", ""), 80))
        csum = html.escape(clamp_sentences(c.get("summary", ""), 220))
        arts: list[str] = []
        raw_articles = [a for a in (c.get("articles") or []) if isinstance(a, dict)]
        for pos, a in enumerate(raw_articles):
            url = a.get("url", "")
            title = html.escape(clean(a.get("title", ""), 140))
            src = html.escape(clean(source_name(a.get("source", "")), 40))
            full = pos < full_per_theme
            link = html.escape(story_url(cfg, url) + ("&utm_content=story" if full else "&utm_content=headline"))
            if full:
                brief = briefs.get(story_sid(url)) if url else None
                asum = html.escape(clamp_sentences(brief or a.get("summary", ""), brief_chars))
                arts.append(
                    f'<tr><td style="padding:16px 0;{st["rule"]}">'
                    f'<h3 style="margin:0;{st["item"]}"><a href="{link}" style="{st["headlink"]}">{title}</a></h3>'
                    + (f'<div style="margin-top:6px;{st["body"]}">{asum}</div>' if asum else "")
                    + _source_line(st, src, feedback_links(cfg, url, locale, large=True))
                    + "</td></tr>"
                )
                continue
            if pos == full_per_theme:
                arts.append(f'<tr><td style="padding:20px 0 0;{st["kicker"]}">{_t(locale, "more_in_theme")}</td></tr>')
            arts.append(
                f'<tr><td style="padding:12px 0;{st["rule"]}">'
                f'<h3 style="margin:0;{st["headline"]}"><a href="{link}" style="{st["headlink"]}">{title}</a></h3>'
                + _source_line(st, src, feedback_links(cfg, url, locale))
                + "</td></tr>"
            )
        article_count = len(raw_articles)
        item_label = _t(locale, "item") if article_count == 1 else _t(locale, "items")
        cat_html.append(
            _table(
                f'<tr><td style="padding:14px 16px;{st["card"]}">'
                f'<div style="{st["kicker"]}">{_t(locale, "theme", idx=idx, total=len(cats), n=article_count, items=item_label)}</div>'
                f'<h2 style="margin:4px 0 0;{st["theme"]}">{name}</h2>'
                + (f'<div style="margin-top:6px;{st["body"]}">{csum}</div>' if csum else "")
                + "</td></tr>",
                "margin:32px 0 0",
            )
            + _table("".join(arts))
        )
    cats_html = "".join(cat_html)
    mins = reading_minutes(tldr_html + intro_html + cats_html, locale)
    subject = _t(locale, "daily_subject", n=n, mins=mins, top=top_title)

    thread_html = ""
    rows = render_storyline_rows(cfg, threads, locale)
    if rows:
        thread_html = (
            f'<h2 style="{st["section"]}">{_t(locale, "threads_daily")}</h2>'
            f'<div style="{st["meta"]}">{_t(locale, "threads_daily_dek")}</div>'
            + _table(rows, "margin-top:4px")
        )

    base = cfg["site_base"].rstrip("/")
    utm = cfg["utm_source"]
    feed_url = f"{base}{site_path(locale, '/')}?utm_source={utm}&utm_content=footer"
    daily_page = f"{base}{site_path(locale, f'/daily/{recap_date}')}?utm_source={utm}&utm_content=footer"
    weekly_url = f"{base}/weekly?utm_source={utm}&utm_content=footer"
    footer = footer_html(
        locale,
        [(daily_page, _t(locale, "web"), ""), (feed_url, _t(locale, "feed"), ""), (weekly_url, _t(locale, "week_link"), "")]
        + language_switch_links(cfg, locale)
        + time_switch_links(cfg, locale, slot)
        + unsubscribe_links(cfg, locale),
    )
    n_cats = len(cats)
    sub_meta = _t(locale, "daily_meta", n=n, cats=n_cats, s="s" if n_cats != 1 else "", mins=mins)
    preheader = html.escape(_preheader(recap, articles, locale))
    community_html = render_community_email(cfg, "daily", recap_date, locale)
    caught_up = (
        f'<div style="margin:32px 0 16px;padding:14px 16px;text-align:center;{st["card"]};'
        f'font-size:{TYPE["body"]}px;line-height:1.5;font-weight:700;color:{INK["text"]}">'
        f'<span style="color:{INK["accent"]}">✓</span> {_t(locale, "caught_up")}</div>'
    )
    inner = f"""\
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all;font-size:1px;line-height:1px">{preheader}{PREHEADER_PAD}</div>
<div {wrapper_attrs(locale)}>
  {header_html(cfg, header_date(recap_date, locale), locale)}
  <h1 style="{st["title"]}">{_t(locale, "daily_h1")}</h1>
  <div style="{st["meta"]}">{sub_meta}</div>
  {tldr_html}
  {video_html}
  {intro_html}
  {community_html}
  {cats_html}
  {thread_html}
  {caught_up}
  {share_html(cfg, daily_page, top_title, locale)}
  {footer}
</div>"""
    edition = locale if slot == "kst" else f"{locale}-{slot}"
    inner = with_utm(cfg, inner, utm_medium="email", utm_campaign=f"daily-{recap_date}-{edition}")
    return subject, email_document(inner, locale, subject)


def render_community_email(cfg: dict, kind: str, edition: str, locale: str = "en") -> str:
    """The "From the community" block: the recap's agent-written thread, or ""
    when there is no valid post or no thread in ``locale`` for this edition."""
    if not edition:
        return ""
    post = community.load_post(kind, edition)
    thread = community.thread_for(post, locale)
    if not thread:
        return ""
    st = styles(locale)
    base = cfg["site_base"].rstrip("/")
    url = html.escape(f"{base}{community.post_path(kind, edition, locale)}?utm_source={cfg['utm_source']}&utm_content=community")
    title = html.escape(clean(str(thread.get("title") or ""), 160))
    n = community.comment_count(thread.get("comments"))
    top = community.top_comment(thread)
    quote_html = ""
    if top:
        first = (community.lines(top.get("body")) or [""])[0]
        quote_html = (
            f'<div style="margin-top:8px;{st["body"]}">'
            f'<strong style="{st["strong"]}">{html.escape(clean(str(top.get("author") or ""), 40))}</strong> '
            f"{html.escape(clamp_sentences(first.replace(chr(96), ''), 200))}</div>"
        )
    period = _t(locale, "period_daily" if kind == "daily" else "period_weekly")
    return (
        f'<div style="margin:8px 0 24px;padding:14px 16px;{st["card"]}">'
        f'<div style="{st["kicker"]}">{_t(locale, "community")}</div>'
        f'<div style="margin-top:4px;{st["item"]}"><a href="{url}" style="{st["headlink"]}">{title}</a></div>'
        f'<div style="margin-top:4px;{st["meta"]}">{html.escape(_t(locale, "community_meta", period=period, n=n))}</div>'
        f"{quote_html}"
        f'<div style="margin-top:4px;font-size:{TYPE["body"]}px;line-height:1.5"><a href="{url}" '
        f'style="display:inline-block;padding:6px 0;font-weight:600;{st["link"]}">{_keep_arrow(_t(locale, "read_thread"))}</a></div></div>'
    )


def render_skill_lab_email(cfg: dict, lab: dict | None) -> str:
    """Render one bounded weekly Skill Lab promotion, or nothing."""
    if not isinstance(lab, dict):
        return ""
    slug = str(lab.get("slug") or "")
    state = str(lab.get("state") or "")
    edition = lab.get("pilot_edition")
    size = lab.get("pilot_size")
    if not SKILL_LAB_SLUG_RE.match(slug) or state not in {"protocol", "published"}:
        return ""
    if not isinstance(edition, int) or not isinstance(size, int):
        return ""
    st = styles("en")
    base = cfg["site_base"].rstrip("/")
    source = quote(str(cfg.get("utm_source") or "email"), safe="")
    detail_url = (
        f"{base}/playbook/lab/{slug}?utm_source={source}"
        f"&utm_medium=email&utm_campaign=skill_lab_{edition}&ref=weekly_email"
    )
    status = "60-second verdict" if state == "published" else "Protocol, no results yet"
    lead = lab.get("verdict") if state == "published" else lab.get("summary")
    cta = "See the evidence" if state == "published" else "Read the protocol"
    return _table(
        f'<tr><td style="padding:14px 16px;{st["card"]}">'
        f'<div style="{st["kicker"]}">Agent Skill Lab · Pilot {edition}/{size}</div>'
        f'<div style="margin-top:4px;{st["item"]}">{html.escape(clean(str(lab.get("title") or "Agent Skill Lab"), 120))}</div>'
        f'<div style="margin-top:8px;{st["kicker_accent"]}">{html.escape(status)}</div>'
        f'<div style="margin-top:2px;{st["body"]}">{html.escape(clamp_sentences(str(lead or ""), 240))}</div>'
        f'<div style="margin-top:4px;font-size:{TYPE["body"]}px;line-height:1.5"><a href="{html.escape(detail_url)}" '
        f'style="display:inline-block;padding:6px 0;font-weight:600;{st["link"]}">{cta}&nbsp;→</a></div>'
        "</td></tr>",
        "margin:32px 0 0",
    )


def render_weekly(
    cfg: dict,
    wk: dict,
    threads: list[dict],
    wiki: list[dict],
    skill_lab: dict | None = None,
    locale: str = "en",
    slot: str = "kst",
) -> tuple[str, str]:
    """Returns (subject, html_body) for the weekly recap in ``locale``."""
    st = styles(locale)
    title = wk.get("title") or f"What happened in AI — week {wk.get('week','')}"
    lead = next((h for h in (wk.get("highlights") or []) if isinstance(h, str) and h.strip()), "")
    subject = (
        _t(locale, "weekly_subject", top=clean(lead.rstrip(". "), 70), range=week_range(wk, locale))
        if lead
        else title
    )
    base = cfg["site_base"].rstrip("/")
    utm = cfg["utm_source"]

    intro = wk.get("intro") or []
    intro_html = "".join(f'<p style="margin:0 0 14px;{st["body"]}">{html.escape(p)}</p>' for p in intro[:2])

    highlights = wk.get("highlights") or []
    hl_html = ""
    if highlights:
        lis = "".join(f'<li style="margin:6px 0">{html.escape(h)}</li>' for h in highlights)
        hl_html = (
            f'<h2 style="{st["section"]}">{_t(locale, "weekly_highlights")}</h2>'
            f'<ul style="margin:6px 0 0;padding-left:20px;{st["body"]}">{lis}</ul>'
        )

    fav = reader_favorites(int(cfg["weekly"].get("max_favorites", 3)))
    fav_html = ""
    if fav:
        chips = " · ".join(f'<span style="{st["strong"]}">{html.escape(source_name(s))}</span>' for s, _ in fav)
        fav_html = (
            f'<div style="margin:20px 0 4px;padding:12px 16px;{st["card"]};{st["body"]}">'
            f"{_t(locale, 'favorites', chips=chips)}</div>"
        )

    per_cat = int(cfg["weekly"]["articles_per_category"])
    cat_html = []
    for c in wk.get("categories") or []:
        arts = []
        for a in (c.get("articles") or [])[:per_cat]:
            url = a.get("url", "")
            t = html.escape(clean(a.get("title", ""), 130))
            src = html.escape(clean(source_name(a.get("source", "")), 32))
            arts.append(
                f'<li style="margin:10px 0;{st["headline"]}">'
                f'<a href="{html.escape(story_url(cfg, url) + "&utm_content=story")}" style="{st["headlink"]}">{t}</a>'
                f'<div style="margin-top:2px;{st["meta"]}">{src}</div></li>'
            )
        cat_html.append(
            f'<div style="margin:24px 0 0"><h3 style="margin:0;{st["item"]}">{html.escape(c.get("name", ""))}</h3>'
            f'<div style="margin-top:4px;{st["body"]}">{html.escape(clamp_sentences(c.get("summary", ""), 220))}</div>'
            f'<ul style="margin:4px 0 0;padding-left:20px">{"".join(arts)}</ul></div>'
        )
    cats_section = f'<h2 style="{st["section"]}">{_t(locale, "by_theme")}</h2>' + "".join(cat_html) if cat_html else ""

    thread_html = ""
    rows = render_storyline_rows(cfg, threads, locale)
    if rows:
        thread_html = f'<h2 style="{st["section"]}">{_t(locale, "threads_weekly")}</h2>' + _table(rows, "margin-top:4px")

    # Like storylines, a localized edition shows only Know-How rows that have
    # a translation, so no English section sits inside a Russian email.
    wiki = [w for w in wiki if locale == "en" or w.get("localized")]
    wiki_html = ""
    if wiki:
        wr = []
        for w in wiki:
            topic_url = f"{base}{site_path(locale if w.get('localized') else 'en', '/topic/' + str(w['slug']))}?utm_source={utm}&utm_content=wiki"
            kind = _t(locale, "obstacle") if w["kind"] == "obstacle" else _t(locale, "solution")
            wr.append(
                f'<tr><td style="padding:14px 0;{st["rule"]}">'
                f'<div style="{st["headline"]}"><a href="{html.escape(topic_url)}" style="{st["headlink"]}">'
                f'{html.escape(clean(w["title"], 120))}&nbsp;→</a></div>'
                f'<div style="margin-top:4px;{st["body"]}">{html.escape(clamp_sentences(w["summary"], 200))}</div>'
                f'<div style="margin-top:4px;{st["meta"]}">{kind}</div></td></tr>'
            )
        wiki_html = (
            f'<h2 style="{st["section"]}">{_t(locale, "wiki")}</h2>'
            f'<div style="{st["meta"]}">{_t(locale, "wiki_dek")}</div>'
            + _table("".join(wr), "margin-top:4px")
        )

    feed_url = f"{base}{site_path(locale, '/')}?utm_source={utm}&utm_content=footer"
    weekly_page = f"{base}{site_path(locale, '/weekly/' + str(wk.get('week', '')))}?utm_source={utm}&utm_content=footer"
    footer = footer_html(
        locale,
        [(weekly_page, _t(locale, "full_recap"), ""), (feed_url, _t(locale, "open_feed"), "")]
        + language_switch_links(cfg, locale)
        + time_switch_links(cfg, locale, slot)
        + unsubscribe_links(cfg, locale),
    )
    pre = clean(highlights[0], 110) if highlights else clean(" ".join(intro[:1]), 110)
    preheader = html.escape(f"{pre}{_t(locale, 'weekly_preheader_tail')}")
    skill_lab_html = render_skill_lab_email(cfg, skill_lab)
    community_html = render_community_email(cfg, "weekly", str(wk.get("week") or ""), locale)
    video_html = video_link_html(cfg, wk, site_path(locale, f"/weekly/{wk.get('week','')}"), _t(locale, "video_weekly"))
    inner = f"""\
<div style="display:none;max-height:0;overflow:hidden;opacity:0;mso-hide:all;font-size:1px;line-height:1px">{preheader}{PREHEADER_PAD}</div>
<div {wrapper_attrs(locale)}>
  {header_html(cfg, _t(locale, "weekly_header"), locale)}
  <h1 style="{st["title"]};margin-bottom:16px">{html.escape(title)}</h1>
  {video_html}
  {intro_html}
  {hl_html}
  <div style="margin-top:24px">{community_html}</div>
  {fav_html}
  {cats_section}
  {thread_html}
  {wiki_html}
  {skill_lab_html}
  <div style="margin-top:32px">{share_html(cfg, weekly_page, title, locale)}</div>
  {footer}
</div>"""
    edition = locale if slot == "kst" else f"{locale}-{slot}"
    inner = with_utm(cfg, inner, utm_medium="email", utm_campaign=f"weekly-{wk.get('week', '')}-{edition}")
    return subject, email_document(inner, locale, subject)


# --------------------------------------------------------------------------- #
# Provider send (broadcast)
# --------------------------------------------------------------------------- #
# An edition is one language at one send time. "kst" is the original 23:00 UTC
# send (08:00 in Seoul); every subscriber from before the time choice is in its
# segments. "us" is 11:30 UTC (07:30 in New York) for English readers who pick it.
SLOTS = ("kst", "us")
EDITIONS = email_editions.editions()


def deliverable(locale: str, slot: str = "kst") -> bool:
    """True when the edition reaches readers: its own segment or its topics."""
    return email_editions.delivery("daily", locale, slot) is not None


def edition_state_key(kind: str, locale: str, slot: str = "kst") -> str:
    """The send-cursor key of an edition: ``daily`` for the original English
    edition, ``daily_ko``, ``daily_en_us``."""
    if locale == "en" and slot == "kst":
        return kind
    return f"{kind}_{locale}" if slot == "kst" else f"{kind}_{locale}_{slot}"


def slot_view(state: dict, slot: str) -> dict:
    """The state an edition at ``slot`` builds from: the US-morning edition
    keeps its own storyline and Skill Lab cursors, so the earlier send does
    not use them up. Its storyline cursor starts from the shared one."""
    if slot == "kst":
        return state
    view = dict(state)
    view["storylines"] = state.get(f"storylines_en_{slot}") or state.get("storylines") or {}
    view["weekly"] = state.get(f"weekly_en_{slot}") or {}
    return view


def send_broadcast(
    cfg: dict,
    api_key: str,
    subject: str,
    html_body: str,
    name: str = "",
    kind: str = "daily",
    locale: str = "en",
    slot: str = "kst",
) -> bool:
    """Send the broadcast. Returns True if sent, False for a clean no-op
    (e.g. the recipient segment is empty — nothing to send, not an error).

    ``name`` is the provider-side internal label shown in the dashboard
    broadcast list (distinct from the subscriber-facing ``subject``). Without
    it Resend lists every broadcast as "Untitled". ``kind`` selects the Resend
    Topic the send scopes to (daily vs weekly), so per-digest opt-outs hold.
    ``locale`` and ``slot`` pick the edition's segment and topic
    (``email_editions.delivery``)."""
    provider = (cfg.get("provider") or "buttondown").lower()
    text_body = html_to_text(html_body)
    if provider == "buttondown":
        if locale != "en":
            print(f"email_send_skipped=true locale={locale} reason=buttondown_single_list")
            return False
        r = requests.post(
            "https://api.buttondown.com/v1/emails",
            headers={"Authorization": f"Token {api_key}"},
            json={"subject": subject, "body": html_body, "email_type": "public"},
            timeout=30,
        )
        r.raise_for_status()
        return True
    elif provider == "resend":
        # Audiences were renamed to Segments; a broadcast targets a segment_id
        # (optionally scoped to a topic_id). `send: true` creates + sends in one
        # call. The unsubscribe link is templated into the body (see footers).
        route = email_editions.delivery(kind, locale, slot)
        from_addr = os.getenv("EMAIL_FROM", "").strip()
        if not route or not from_addr:
            raise RuntimeError(f"resend requires a segment or topics for the {locale} {slot} edition, and EMAIL_FROM")
        if route.routed:
            # The edition shares the default segment: give every reader there an
            # explicit choice for its topic first, so no one gets it by default.
            stats = resend_topics.reconcile_opt_outs(resend_topics.Resend(api_key), route.segment, [route.topic])
            print(
                f"email_routed_check edition={email_editions.edition_key(locale, slot)} kind={kind} "
                f"contacts={stats['contacts']} set_opt_out={stats['set_opt_out']} "
                f"recipients={len(stats['opted_in'][route.topic])}"
            )
            if not stats["opted_in"][route.topic]:
                print(f"email_send_skipped=true locale={locale} slot={slot} reason=no_topic_subscribers")
                return False
        payload = {
            "segment_id": route.segment,
            "from": from_addr,
            "subject": subject,
            "html": html_body,
            "text": text_body,
            "send": True,
        }
        if name:
            payload["name"] = name
        if route.topic:
            payload["topic_id"] = route.topic
        r = requests.post(
            "https://api.resend.com/broadcasts",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=30,
        )
        # An empty recipient segment is "nothing to send", not a failure: Resend
        # returns 422 "...has no contacts". No-op cleanly instead of crashing the
        # job, the same way we no-op when secrets are absent.
        if r.status_code == 422:
            try:
                msg = (r.json().get("message") or "").lower()
            except Exception:
                msg = r.text.lower()
            if "no contacts" in msg:
                print("email_send_skipped=true reason=empty_segment provider=resend")
                return False
        r.raise_for_status()
        return True
    else:
        raise RuntimeError(f"unknown email provider: {provider}")


def test_body(cfg: dict, html_body: str) -> str:
    """A broadcast body made safe for a one-off test email: Resend fills
    ``{{{...}}}`` tokens only in broadcasts, so the unsubscribe token points at
    the signup page and any other token is dropped."""
    body = html_body.replace("{{{RESEND_UNSUBSCRIBE_URL}}}", f"{cfg['site_base'].rstrip('/')}/subscribe")
    return re.sub(r"\{\{\{[^}]*\}\}\}", "", body)


def send_test(cfg: dict, api_key: str, to: str, subject: str, html_body: str, kind: str, locale: str) -> None:
    """Send one edition to a single address as a normal (non-broadcast)
    Resend email. Never touches a segment, a topic, or the send cursor."""
    if (cfg.get("provider") or "").lower() != "resend":
        raise RuntimeError("test sends need provider: resend")
    from_addr = os.getenv("EMAIL_FROM", "").strip()
    if not from_addr:
        raise RuntimeError("test sends need EMAIL_FROM")
    body = test_body(cfg, html_body)
    payload = {
        "from": from_addr,
        "to": [to],
        "subject": f"[TEST {kind} {locale}] {subject}",
        "html": body,
        "text": html_to_text(body),
    }
    r = requests.post("https://api.resend.com/emails", headers={"Authorization": f"Bearer {api_key}"}, json=payload, timeout=30)
    r.raise_for_status()


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def _latest_daily() -> dict | None:
    """The most recent committed daily recap — ``data/daily/latest.json``, the
    same file the ``/daily`` page serves. None when no recap exists yet (the
    email then no-ops cleanly rather than falling back to the raw feed)."""
    p = ROOT / "data" / "daily" / "latest.json"
    if not p.exists():
        return None
    try:
        recap = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
    return recap if isinstance(recap, dict) and recap.get("categories") else None


def localized_or_english(kind: str, recap: dict, ident: str, locale: str) -> tuple[dict, str]:
    """The recap to render for ``locale`` and the locale it is actually in.

    A Korean edition uses the agent-written translation when it is fresh for
    the English recap; otherwise it renders the English email. Only dry runs
    and test sends mail that fallback: ``main`` holds a real send without a
    translation (see ``has_translation``)."""
    if locale == "en":
        return recap, "en"
    localized = recap_i18n.load_localized(kind, ident, locale)
    if localized is None:
        print(f"email_locale_fallback=en locale={locale} kind={kind} id={ident} reason=no_fresh_translation")
        return recap, "en"
    return localized, locale


def has_translation(kind: str, ident: str, locale: str) -> bool:
    """Whether ``locale`` has a fresh agent translation of this recap."""
    if locale == "en":
        return True
    return recap_i18n.load_localized(kind, ident, locale) is not None


def build_daily(
    cfg: dict, state: dict, locale: str = "en", slot: str = "kst"
) -> tuple[str, str, list[dict], str] | None:
    """Returns (subject, body, threads, recap_date), or None when there is no
    daily recap to send (clean no-op)."""
    recap = _latest_daily()
    if not recap:
        return None
    recap_date = (recap.get("date") or "").strip()
    threads = storyline_deltas(slot_view(state, slot), int(cfg["daily"]["max_threads"]))
    source, used = localized_or_english("daily", recap, recap_date, locale)
    subject, body = render_daily(cfg, source, localize_threads(threads, used), used, slot)
    return subject, body, threads, recap_date


def _latest_weekly() -> dict | None:
    idx_path = ROOT / "data" / "weekly" / "index.json"
    if not idx_path.exists():
        return None
    try:
        idx = json.loads(idx_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    rows = [r for r in (idx if isinstance(idx, list) else []) if r.get("end")]
    if not rows:
        return None
    top = max(rows, key=lambda r: r.get("end", ""))
    wk_path = ROOT / "data" / "weekly" / (top.get("path") or f"{top.get('week','')}.json")
    if not wk_path.exists():
        return None
    try:
        return json.loads(wk_path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _skill_lab_date(value: object) -> date | None:
    raw = str(value or "")
    if not SKILL_LAB_DATE_RE.match(raw):
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _valid_skill_lab_summary(row: object) -> bool:
    return (
        isinstance(row, dict)
        and row.get("schema_version") == 1
        and SKILL_LAB_ID_RE.match(str(row.get("id") or "")) is not None
        and SKILL_LAB_SLUG_RE.match(str(row.get("slug") or "")) is not None
        and isinstance(row.get("pilot_edition"), int)
        and not isinstance(row.get("pilot_edition"), bool)
        and 0 <= row["pilot_edition"] <= 3
        and row.get("pilot_size") == 3
        and row.get("state") in {"protocol", "published"}
        and _skill_lab_date(row.get("date")) is not None
        and _skill_lab_date(row.get("featured_until")) is not None
        and SKILL_LAB_SHA256_RE.match(str(row.get("content_sha256") or "")) is not None
        and row.get("url") == f"/playbook/lab/{row.get('slug')}"
    )


def _sent_skill_lab_ids(state: dict | None) -> set[str]:
    weekly = state.get("weekly", {}) if isinstance(state, dict) else {}
    raw_ids = weekly.get("sent_skill_lab_ids", []) if isinstance(weekly, dict) else []
    if not isinstance(raw_ids, list):
        return set()
    return {
        item
        for item in raw_ids
        if isinstance(item, str) and SKILL_LAB_ID_RE.match(item)
    }


def advance_weekly_state(state: dict, week_key: str, skill_lab_id: str = "") -> None:
    """Advance weekly idempotency and the small, PII-free Lab send cursor."""
    weekly = state.get("weekly", {})
    weekly = dict(weekly) if isinstance(weekly, dict) else {}
    raw_ids = weekly.get("sent_skill_lab_ids", [])
    sent_ids: list[str] = []
    if isinstance(raw_ids, list):
        for item in raw_ids:
            if (
                isinstance(item, str)
                and SKILL_LAB_ID_RE.match(item)
                and item not in sent_ids
            ):
                sent_ids.append(item)
    if SKILL_LAB_ID_RE.match(skill_lab_id) and skill_lab_id not in sent_ids:
        sent_ids.append(skill_lab_id)
    weekly["last_sent_week"] = week_key
    weekly["sent_skill_lab_ids"] = sent_ids[-4:]
    state["weekly"] = weekly


def skill_lab_in_window(
    start: str,
    end: str,
    sent_ids: set[str] | None = None,
) -> dict | None:
    """Return the newest unsent Lab record eligible for this weekly send."""
    start_date = _skill_lab_date(start)
    end_date = _skill_lab_date(end)
    if start_date is None or end_date is None or start_date > end_date:
        return None
    try:
        index = validate_skill_lab_store(SKILL_LAB_DIR, check=True)
    except Exception:
        return None
    if not isinstance(index, list) or len(index) > 4 or not all(
        _valid_skill_lab_summary(row) for row in index
    ):
        return None
    sent_ids = sent_ids or set()
    candidates = [
        row
        for row in index
        if _skill_lab_date(row["date"]) <= end_date
        and _skill_lab_date(row["featured_until"]) >= end_date
        and row["id"] not in sent_ids
    ]
    candidates.sort(
        key=lambda row: (row["pilot_edition"], row["date"]),
        reverse=True,
    )
    for row in candidates:
        slug = str(row["slug"])
        try:
            source = (SKILL_LAB_DIR / f"{slug}.json").read_bytes()
            if hashlib.sha256(source).hexdigest() != row["content_sha256"]:
                return None
            record = json.loads(source)
        except Exception:
            return None
        if (
            isinstance(record, dict)
            and all(record.get(field) == row.get(field) for field in SKILL_LAB_SUMMARY_FIELDS)
            and not validate_skill_lab_record(record)
        ):
            return record
        return None
    return None


def build_weekly(
    cfg: dict,
    state: dict | None = None,
    locale: str = "en",
    slot: str = "kst",
) -> tuple[str, str, dict, int, int, int, str]:
    wk = _latest_weekly()
    if not wk:
        raise RuntimeError("no weekly recap to render")
    start, end = wk.get("start", ""), wk.get("end", "")
    threads = storylines_in_window(start, end, int(cfg["weekly"]["max_threads"]))
    wiki = wiki_in_window(start, end, int(cfg["weekly"]["max_wiki"]))
    skill_lab = skill_lab_in_window(start, end, _sent_skill_lab_ids(slot_view(state or {}, slot)))
    source, used = localized_or_english("weekly", wk, str(wk.get("week") or ""), locale)
    subject, body = render_weekly(
        cfg, source, localize_threads(threads, used), localize_wiki(wiki, used), skill_lab, used, slot
    )
    skill_lab_id = str(skill_lab.get("id") or "") if skill_lab else ""
    return subject, body, wk, len(threads), len(wiki), int(skill_lab is not None), skill_lab_id


def advance_storylines(state: dict, key: str, threads: list[dict]) -> None:
    """Mark the threads an edition mailed as seen under its storyline cursor."""
    cur = state.get(key) or (state.get("storylines") if key != "storylines" else {}) or {}
    seen = set(cur.get("seen_sids") or [])
    newest = cur.get("sent_through") or ""
    for t in threads:
        seen.update(t["member_sids"])
        if t["last_updated"] > newest:
            newest = t["last_updated"]
    state[key] = {"sent_through": newest, "seen_sids": sorted(seen)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Send the email digest")
    ap.add_argument("--kind", choices=["daily", "weekly"], default="daily")
    ap.add_argument(
        "--locale",
        choices=["all", *LOCALES],
        default="all",
        help="language edition(s) to build and send; all = English then Korean",
    )
    ap.add_argument(
        "--slot",
        choices=["all", *SLOTS],
        default="kst",
        help="send time: kst = the original 23:00 UTC send (default), us = 11:30 UTC English",
    )
    ap.add_argument("--dry-run", action="store_true", help="render to stdout, never send, never touch state")
    ap.add_argument("--force", action="store_true", help="ignore the already-sent guard")
    ap.add_argument(
        "--test",
        action="store_true",
        help="send each edition only to EMAIL_TEST_TO, ignore the already-sent guard, never touch state",
    )
    args = ap.parse_args()

    cfg = load_config()
    state = load_state()
    today = datetime.now().strftime("%Y-%m-%d")
    editions = [
        (locale, slot)
        for locale, slot in EDITIONS
        if args.locale in ("all", locale) and args.slot in ("all", slot)
    ]
    if not editions:
        print(f"email_send_skipped=true kind={args.kind} reason=no_edition locale={args.locale} slot={args.slot}")
        return 0

    # Build every edition before sending anything, so each one reads the same
    # cursor state (the English send advances the storyline cursor).
    builds: list[dict] = []
    for locale, slot in editions:
        label = "" if (locale, slot) == ("en", "kst") else f" [{locale}{'' if slot == 'kst' else ' ' + slot}]"
        state_key = edition_state_key(args.kind, locale, slot)
        if args.kind == "weekly":
            build_state = {} if args.force else state
            subject, body, wk, n_threads, n_wiki, n_skill_lab, skill_lab_id = build_weekly(
                cfg, build_state, locale, slot
            )
            week_key = wk.get("week", "")
            builds.append(
                {
                    "locale": locale,
                    "slot": slot,
                    "subject": subject,
                    "body": body,
                    "already_sent": state.get(state_key, {}).get("last_sent_week") == week_key,
                    "guard_reason": "already_sent_week",
                    "summary": f"week={week_key} threads={n_threads} wiki={n_wiki} skill_lab={n_skill_lab}",
                    "name": f"Weekly recap — {week_key or today}{label}",
                    "week_key": week_key,
                    "skill_lab_id": skill_lab_id,
                    "state_key": state_key,
                    "translated": has_translation("weekly", week_key, locale),
                }
            )
        else:
            built = build_daily(cfg, state, locale, slot)
            if built is None:
                # No curated recap committed yet — no-op cleanly (never the raw feed).
                print("email_send_skipped=true kind=daily reason=no_recap")
                return 0
            subject, body, threads, recap_date = built
            # Guard on the recap's own date, not the calendar day: send the latest
            # recap once, re-send only when a newer recap appears.
            builds.append(
                {
                    "locale": locale,
                    "slot": slot,
                    "subject": subject,
                    "body": body,
                    "already_sent": state.get(state_key, {}).get("last_sent_date") == recap_date,
                    "guard_reason": "already_sent_recap",
                    "summary": f"recap_date={recap_date} threads={len(threads)}",
                    "name": f"Daily brief — {recap_date or today}{label}",
                    "threads": threads,
                    "recap_date": recap_date,
                    "state_key": state_key,
                    "translated": has_translation("daily", recap_date, locale),
                }
            )

    if args.dry_run:
        for b in builds:
            print(f"<!-- locale: {b['locale']} slot: {b['slot']} subject: {b['subject']} -->")
            print(b["body"])
            print(f"\n<!-- kind={args.kind} locale={b['locale']} slot={b['slot']} {b['summary']} -->")
        return 0

    api_key = os.getenv("EMAIL_API_KEY", "").strip()
    enabled = bool(cfg.get("enabled")) and bool(api_key)
    if not enabled:
        # Secrets-gated no-op, like PostHog when unconfigured.
        print("email_send_skipped=true reason=disabled_or_no_api_key")
        return 0

    if args.test:
        to = os.getenv("EMAIL_TEST_TO", "").strip()
        if not to:
            print("email_test_failed=true reason=no_EMAIL_TEST_TO")
            return 1
        failed = False
        for b in builds:
            tag = b["locale"] if b["slot"] == "kst" else f"{b['locale']}-{b['slot']}"
            try:
                send_test(cfg, api_key, to, b["subject"], b["body"], args.kind, tag)
            except Exception as exc:
                failed = True
                print(f"email_test_failed=true kind={args.kind} locale={b['locale']} slot={b['slot']} error={str(exc)[:200]}")
                continue
            print(f"email_test_sent=true kind={args.kind} locale={b['locale']} slot={b['slot']} {b['summary']}")
        return 1 if failed else 0

    provider = (cfg.get("provider") or "").lower()
    reader_links = None
    failed = False
    for b in builds:
        locale, slot = b["locale"], b["slot"]
        where = f"kind={args.kind} locale={locale} slot={slot}"
        if b["already_sent"] and not args.force:
            print(f"email_skipped=true {where} reason={b['guard_reason']}")
            continue
        if provider == "resend" and not email_editions.delivery(args.kind, locale, slot):
            print(f"email_send_skipped=true {where} reason=not_configured")
            continue
        if not b["translated"]:
            # Never mail the English recap to a translated edition's readers.
            # The cursor stays put and the run fails, so the gap is visible and
            # a re-run after the translation lands sends the right language.
            failed = True
            print(f"email_send_held=true {where} reason=no_fresh_translation {b['summary']}")
            continue
        if reader_links is None:
            reader_links = (
                provider == "resend"
                and bool(cfg.get("reader_id_links", True))
                and ensure_reader_id_property(api_key)
            )
            print(f"email_reader_links={'on' if reader_links else 'off'}")
        body = tag_reader_links(cfg, b["body"]) if reader_links else b["body"]
        try:
            sent = send_broadcast(cfg, api_key, b["subject"], body, b["name"], kind=args.kind, locale=locale, slot=slot)
        except Exception as exc:  # one edition failing must not block the others
            failed = True
            print(f"email_send_failed=true {where} error={str(exc)[:200]}")
            continue
        if not sent:
            # Nothing was sent (e.g. empty recipient segment). Leave the cursor
            # untouched so the next run re-attempts once contacts exist.
            print(f"email_send_skipped=true {where} reason=nothing_sent")
            continue

        # Advance the cursor only after a successful send, so a failure re-sends
        # rather than silently dropping a period. Save after each edition so a
        # later failure never re-sends one that already went out.
        if args.kind == "weekly":
            if (locale, slot) == ("en", "kst"):
                advance_weekly_state(state, b["week_key"], b["skill_lab_id"])
            elif locale == "en":
                view = {"weekly": state.get(b["state_key"]) or {}}
                advance_weekly_state(view, b["week_key"], b["skill_lab_id"])
                state[b["state_key"]] = view["weekly"]
            else:
                state[b["state_key"]] = {"last_sent_week": b["week_key"]}
        else:
            state[b["state_key"]] = {"last_sent_date": b["recap_date"]}
            if locale == "en":
                advance_storylines(state, "storylines" if slot == "kst" else f"storylines_en_{slot}", b["threads"])
        save_state(state)
        print(f"email_sent=true {where} {b['summary']}")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
