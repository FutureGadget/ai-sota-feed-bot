"""The content of the pages a script draws, as HTML in the page itself.

``/playbook`` (every language), ``/models``, ``/models/compare`` and
``/storylines`` draw themselves in the browser. Without their script a reader,
a search engine and an AI assistant saw a menu and the word "Loading". Every
render writes the page's default view between its seed markers, from the data
the script fetches, with the markup the script writes. The script then draws
the same thing over it, so nothing moves or doubles.

Two renderers can drift, so ``tests/test_page_seeds.py`` runs each page's own
script on the committed data and compares the two. Change the markup in both.

:func:`build` returns ``{language: {region: block}}`` for
``render_home.write_pages``. A page with nothing to show has no block and keeps
what it has. Nothing here reads a clock: the same data gives the same bytes.
"""

from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import home_sections  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402
import source_labels  # noqa: E402
import topic_links  # noqa: E402

MODEL_CAP = 30  # MODEL_CAP in web/models.html
SOURCE_ACRONYMS = {"ai", "ml", "llm", "aws", "api", "sdk", "gpu"}
EFFORT_RANK = {"low": 1, "medium": 2, "high": 3}
TONES = ("launch", "rising", "turn", "now", "resolved", "alert")


def esc(value: Any) -> str:
    """The pages' ``esc()``."""
    text = "" if value is None else str(value)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def fixed(value: float, digits: int) -> str:
    """``Number.prototype.toFixed``: the exact double, ties away from zero."""
    return str(Decimal(value).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP))


def grouped(value: float, digits: int = 0) -> str:
    """``toLocaleString('en-US')`` with at most ``digits`` decimals. It rounds the
    shortest decimal of the double, not the exact one ``toFixed`` rounds."""
    whole, _, rest = f"{Decimal(repr(value)).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP):,f}".partition(".")
    rest = rest.rstrip("0")
    return f"{whole}.{rest}" if rest else whole


def http_url(value: Any) -> str:
    text = str(value or "")
    return esc(text) if text.startswith(("http://", "https://")) else ""


def parse_time(value: Any) -> datetime | None:
    return home_sections.when(value.replace("Z", "+00:00") if isinstance(value, str) else value)


def short_day(value: Any) -> str:
    """``Dec 24, 2026``, as the pages print a timestamp's day."""
    at = parse_time(value)
    return locales.format_date(locales.DEFAULT, "edition", at.date()) if at else "unknown"


# --- /playbook -------------------------------------------------------------------


def playbook_edition(data_dir: Path, code: str) -> dict | None:
    """The edition ``/api/playbook?locale=<code>`` answers with (api/playbook.js)."""
    ctx = home_sections.Context(code, data_dir, render_home.WEB_DIR)
    localized = ctx.read(f"i18n/{code}/playbook/latest.json") if ctx.localized else None
    edition = localized if localized is not None else ctx.read("playbook/latest.json")
    return edition if isinstance(edition, dict) and edition.get("cards") else None


def _source_name(slug: str, names: dict[str, str], unknown: str) -> str:
    slug = slug.strip()
    if not slug:
        return unknown
    return names.get(slug) or " ".join(
        w.upper() if w.lower() in SOURCE_ACRONYMS else w[0].upper() + w[1:] for w in re.split(r"[_\s]+", slug) if w
    )


def playbook_blocks(data_dir: Path, code: str) -> dict[str, str]:
    edition = playbook_edition(data_dir, code)
    if edition is None:
        return {}
    ui = locales.ui(code)
    t = lambda key: esc(ui[key])  # noqa: E731
    names = source_labels.source_names()
    areas = {
        "memory": "memory", "tool use": "toolUse", "orchestration": "orchestration", "evals": "evals",
        "reliability": "reliability", "cost & latency": "cost", "safety": "safety", "retrieval": "retrieval",
    }

    def area_label(card: dict) -> str:
        area = str(card.get("area") or "").strip()
        key = areas.get(area.lower())
        return ui[f"playbook.area.{key}"] if key else area

    def effort(card: dict) -> str:
        level = str(card.get("effort") or "").lower()
        if level not in EFFORT_RANK:
            return ""
        label = esc(ui["playbook.effortLevel"].replace("{level}", ui[f"playbook.effort{level.capitalize()}"]))
        segments = "".join(f'<span class="pb-eff-seg{" on" if n <= EFFORT_RANK[level] else ""}"></span>' for n in (1, 2, 3))
        return (
            f'<span class="pb-effort" title="{label}"><span>{t("playbook.effort")}</span>'
            f'<span class="pb-eff-bar" role="img" aria-label="{label}">{segments}</span></span>'
        )

    def part(card: dict, field: str, css: str, label: str) -> str:
        return f'<div class="{css}"><span class="pb-label">{label}</span><p>{esc(card[field])}</p></div>' if card.get(field) else ""

    def record(card: dict) -> str:
        href = http_url(card.get("source_url") or card.get("url"))
        topic = str(card.get("topic_url") or "")
        name = _source_name(str(card["source"]), names, ui["source.unknown"]) if card.get("source") else ui["playbook.sourceFallback"]
        area = area_label(card)
        return "".join((
            '<article class="pb-record"><div class="pb-rail">',
            f'<span class="pb-area">{esc(area)}</span>' if area else "",
            effort(card),
            f'</div><div class="pb-body"><h2 class="pb-title">{esc(card.get("title") or ui["playbook.untitled"])}</h2>',
            part(card, "problem", "pb-signal", t("playbook.signal")),
            part(card, "apply", "pb-apply", t("playbook.apply")),
            part(card, "result", "pb-expected", f'→ {t("playbook.expected")}'),
            f'<p class="pb-source"><span>{t("playbook.source")}</span><a href="{href}" target="_blank" rel="noopener" data-track="playbook-link">{esc(name)} →</a></p>' if href else "",
            f'<p class="pb-source"><span>{t("playbook.topic")}</span><a href="{topic}" data-track="playbook-topic">{t("playbook.topicLink")} →</a></p>'
            if re.fullmatch(r"/topic/[a-z0-9-]+", topic) else "",
            "</div></article>",
        ))

    cards = [c for c in edition["cards"] if isinstance(c, dict)]
    n, day = len(cards), str(edition.get("date") or "")
    many = "One" if n == 1 else "Many"

    def counted(key: str) -> str:
        return esc(ui[f"playbook.{key}{many}"].replace("{date}", day).replace("{count}", str(n)))

    thesis = t("playbook.thesis")
    for name, key in (("signal", "thesisSignal"), ("apply", "thesisApply"), ("result", "thesisResult")):
        thesis = thesis.replace(f"{{{name}}}", f'<strong>{t(f"playbook.{key}")}</strong>')
    intro = edition.get("intro")
    paragraphs = intro if isinstance(intro, list) else re.split(r"\n{2,}", str(intro or ""))
    paragraphs = [str(p).strip() for p in paragraphs if str(p).strip()]
    covered = list(dict.fromkeys(filter(None, map(area_label, cards))))
    separator = '<span class="sep">·</span>'
    long_day = locales.format_date(code, "long", datetime.fromisoformat(day).date())
    html = "".join((
        f'<section class="pb-hero"><p class="pb-kicker">{esc(ui["playbook.kicker"].replace("{date}", long_day))}</p>',
        f'<h2 class="pb-headline">{counted("headline")}</h2><p class="pb-thesis">{thesis}</p>',
        f'<div class="pb-intro">{"".join(f"<p>{esc(p)}</p>" for p in paragraphs)}</div>' if paragraphs else "",
        f'<p class="pb-covers"><b>{t("playbook.covers")}</b>{separator.join(map(esc, covered))}</p>' if covered else "",
        f'</section><div class="pb-list">{"".join(map(record, cards))}</div><p class="pb-end">{counted("end")}</p>',
    ))
    return {"playbook-meta": counted("meta"), "playbook": html, "playbook-topics": _techniques_by_topic(data_dir, code, ui)}


def _techniques_by_topic(data_dir: Path, code: str, ui: dict[str, str]) -> str:
    """Every published technique under its topic, folded. The list is the only
    way to an older card without the script: each links to its topic page,
    which holds the card in full. No script draws over this one."""
    links = topic_links.load(data_dir, render_home.WEB_DIR, code)
    pages = topic_links.topic_pages(data_dir, render_home.WEB_DIR, code)
    lang = lambda mark: f' lang="{mark}"' if mark else ""  # noqa: E731
    order = {p.topic: at for at, p in enumerate(home_sections.PROBLEMS)}
    groups = []
    for slug in sorted(links.techniques, key=lambda s: (order.get(s, len(order)), s)):
        cards = sorted(links.techniques[slug], key=lambda c: (c.day, c.id), reverse=True)
        items = "".join(f'<li{lang(c.lang)}>{esc(c.text["title"])}</li>' for c in cards)
        page = pages[slug]
        groups.append(f'<h3><a href="{esc(page.href)}"{lang(page.lang)}>{esc(page.title)}</a></h3><ul>{items}</ul>')
    if not groups:
        return ""
    total = sum(map(len, links.techniques.values()))
    return f'<details class="pb-all"><summary>{esc(ui["playbook.allByTopic"].replace("{count}", str(total)))}</summary><div>{"".join(groups)}</div></details>'


# --- /models -----------------------------------------------------------------------

UNDISCLOSED = '<span class="mr-undisclosed">undisclosed</span>'
NO_VALUE = '<span class="mr-undisclosed">-</span>'


def _slug_groups(models: list[dict]) -> list[list[dict]]:
    groups: dict[str, list[dict]] = {}
    for m in models:
        groups.setdefault(m.get("url_slug") or m.get("base_slug") or m.get("slug"), []).append(m)
    return list(groups.values())


def _primary(group: list[dict]) -> dict:
    return next((m for m in group if m.get("primary")), group[0])


def _name(m: dict) -> str:
    return m.get("display_name") or m.get("name") or ""


def _href(m: dict) -> str:
    return "/models/" + quote(str(m.get("url_slug") or m.get("base_slug") or m.get("slug")), safe="")


def per_million(value: Any) -> str:
    if not is_number(value):
        return UNDISCLOSED
    text = fixed(value, 2)
    return f"${text if value < 10 else text.removesuffix('.00')}/1M"


def _price_cell(m: dict) -> str:
    offer = m.get("pricing") or {}
    if m.get("price_input_per_1m") is not None:
        fee = offer.get("request_usd") or 0
        extra = f'<span class="mr-stat-qualifier">+ ${esc(fee)}/request</span>' if fee > 0 else ""
        return per_million(m["price_input_per_1m"]) + extra
    last = (offer.get("rates") or {}).get("input") if offer.get("stale") else None
    if not is_number(last):
        return UNDISCLOSED
    checked = str(offer["checked_at"])[:10] if offer.get("checked_at") else "earlier"
    return (
        f'{per_million(last)}<span class="mr-stat-qualifier" title="Last checked {esc(checked)}; no longer verified against '
        'the upstream catalog, so excluded from the frontier">stale</span>'
    )


def tokens(value: Any) -> str:
    if not value:
        return NO_VALUE
    if value >= 1e6:
        return f"{fixed(value / 1e6, 2).rstrip('0').rstrip('.')}M"
    return f"{fixed(value / 1e3, 0)}K"


def _model_row(m: dict, rank: int, variants: int) -> str:
    frontier = m.get("frontier") or {}
    entry = frontier.get("aa_intelligence_index") or {}
    title = "On the price/capability frontier" + {
        "per_token_price_proxy": " (token price proxy)", "measured_per_task": " (measured per-task cost)",
    }.get(entry.get("cost_basis"), "")
    tag = f'<span class="mr-frontier-tag" title="{title}">Frontier</span>' if entry.get("on_frontier") is True else ""
    fresh = m.get("new")
    new = f'<span class="mr-new-tag" title="{"Released" if fresh["basis"] == "released" else "Listed"} {short_day(fresh["date"])}">New</span>' if fresh else ""
    more = variants - 1
    s = "" if more == 1 else "s"
    badge = (
        f'<span class="mr-variant-badge" title="{more} other reasoning-effort variant{s} of this model collapsed into this row">+{more} variant{s}</span>'
        if more else ""
    )
    weights = {True: '<span class="mr-badge">Open weights</span>', False: '<span class="mr-badge mr-badge-closed">Closed</span>'}.get(m.get("open_weights"), "")
    qualifier = lambda label: f'<span class="mr-stat-qualifier">{esc(label)}</span>' if label else ""  # noqa: E731
    stat = lambda label, value, css="": (  # noqa: E731
        f'<span class="mr-stat{css}"><span class="mr-stat-label">{label}</span><span class="mr-stat-value">{value}</span></span>'
    )
    deepswe = frontier.get("deepswe_pass_at_1") or {}
    qualifies = deepswe.get("on_frontier") is True and deepswe.get("qualifying_metric_value") is not None
    passed = deepswe["qualifying_metric_value"] if qualifies else m.get("deepswe_pass_at_1")
    cost = deepswe.get("qualifying_cost") if qualifies else m.get("deepswe_cost_per_task_usd")
    measured = ""
    if passed is not None:
        effort = qualifier((qualifies and deepswe.get("qualifying_variant")) or m.get("deepswe_effort"))
        spent = f"${fixed(cost, 3 if cost < 1 else 2)}" if is_number(cost) else UNDISCLOSED
        measured = stat("DeepSWE pass@1", f"{fixed(passed * 100, 1)}%{effort}", " mr-stat-extra") + stat("Cost/task", spent, " mr-stat-extra")
    score = m.get("aa_intelligence_index")
    slug = esc(m.get("url_slug") or m.get("base_slug") or m.get("slug") or "")
    return "".join((
        f'<li class="mr-row"><a class="mr-row-link" href="{_href(m)}" data-model-slug="{slug}" data-track="models-row-link">',
        f'<span class="mr-rank" aria-hidden="true">{rank:02d}</span><span class="mr-row-main">',
        f'<span class="mr-row-name">{esc(_name(m))}{new}{tag}{badge}</span>',
        f'<span class="mr-row-org">{esc(m["organization"]) if m.get("organization") else UNDISCLOSED}{weights}</span></span><span class="mr-row-stats">',
        stat("Intelligence", (grouped(score, 1) + qualifier(m.get("variant_label"))) if is_number(score) else NO_VALUE),
        stat("Input /1M", _price_cell(m)),
        stat("Context", tokens((m.get("pricing") or {}).get("context_length"))),
        measured,
        '</span><span class="mr-row-chevron" aria-hidden="true">&rsaquo;</span></a></li>',
    ))


def models_blocks(artifact: dict) -> dict[str, str]:
    """The ranked list as it opens: every model once, by intelligence index."""
    groups = _slug_groups(artifact.get("models") or [])
    scored = lambda m: m.get("aa_intelligence_index")  # noqa: E731
    # With no Artificial Analysis scores the page ranks by another measure; it
    # keeps the last ranked list until they are back.
    if not any(scored(m) is not None for group in groups for m in group):
        return {}
    variants = {id(_primary(g)): len({m.get("variant_label") for m in g}) for g in groups}
    models = [_primary(g) for g in groups]
    ranked = sorted((m for m in models if scored(m) is not None), key=scored, reverse=True) + [m for m in models if scored(m) is None]
    shown, total = ranked[:MODEL_CAP], len(ranked)
    on_frontier = sum(((m.get("frontier") or {}).get("aa_intelligence_index") or {}).get("on_frontier") is True for m in models)
    new = sum(1 for m in models if m.get("new"))
    waiting = sorted(
        (m for m in models if scored(m) is None and {"first_party", "openrouter"} & set(m.get("joined_sources") or [])),
        key=lambda m: str(m.get("catalog_added_at") or m.get("release_date") or ""), reverse=True,
    )[:3]
    listed = ", ".join(f'<a href="{_href(m)}" data-model-radar-target="announcement">{esc(_name(m))}</a>' for m in waiting)
    announced = (
        '<aside class="mr-release-callout"><strong>Awaiting independent measurements</strong>'
        f'<p>Recently listed: {listed}. Prices appear when a provider offer is available; scores follow independent evaluation.</p></aside>'
        if waiting else ""
    )
    counted = f"Showing the top {len(shown)} of {total} tracked models." if len(shown) < total else f"Showing all {total} tracked models."
    contexts = '<option value="0" selected>Any</option>' + "".join(f'<option value="{n}">{tokens(n)} or more</option>' for n in (200000, 500000, 1000000))
    html = "".join((
        f'<section class="mr-hero"><p class="mr-kicker">Prices and benchmarks · updated {short_day(artifact.get("generated_at"))}</p>',
        '<h2 class="mr-headline">Every model, ranked</h2>',
        '<p class="mr-thesis">A new model drops - is it real, what does it cost, and should you route to it? '
        'Launch identity is linked to the originating lab announcement. Capability and price are shown '
        f'only when independent sources have published them.</p>{announced}</section>',
        f'<div class="mr-controls" id="list"><p>{counted}</p>',
        '<div class="mr-sort-control"><label for="sortSelect">Order by</label><select id="sortSelect" class="mr-sort-select">'
        '<option value="aa_intelligence_index" selected>Intelligence index</option>'
        '<option value="price_blended_per_1m">Blended price, low to high</option></select></div>',
        f'<div class="mr-sort-control"><label for="contextSelect">Context</label><select id="contextSelect" class="mr-sort-select">{contexts}</select></div>',
        '<label class="mr-check"><input type="checkbox" id="toolsOnly"> Accepts tools</label>',
        f'<button type="button" class="mr-toggle" id="toggleNew" aria-pressed="false">New only ({new})</button>' if new else "",
        f'<button type="button" class="mr-toggle" id="toggleFrontier" aria-pressed="false">Frontier only ({on_frontier})</button>' if on_frontier else "",
        f'<button type="button" class="mr-toggle" id="toggleAll" aria-pressed="false">Show all {total} models</button>' if total > MODEL_CAP else "",
        '</div><section class="mr-list-section"><ol class="mr-list">',
        "".join(_model_row(m, at, variants[id(m)]) for at, m in enumerate(shown, 1)),
        f'</ol></section><div class="mr-sources">{_model_sources(artifact.get("sources") or {})}</div>',
    ))
    return {"models-meta": f"{total} models tracked", "models": html}


def _model_sources(sources: dict) -> str:
    def item(key: str, fallback: str) -> str:
        source = sources.get(key) or {}
        label, url = esc(source.get("attribution") or fallback), http_url(source.get("url"))
        return f'<a href="{url}" target="_blank" rel="noopener">{label}</a>' if url else label

    def available(key: str) -> bool:
        return bool((sources.get(key) or {}).get("available"))

    aa = "" if available("artificial_analysis") else (
        ' <span class="mr-source-status">- not yet connected on this deployment; intelligence scores are unavailable.</span>'
    )
    deepswe = (
        " - the only measured (not per-token-estimated) cost per task in this catalog."
        if available("deepswe") else ' <span class="mr-source-status">- not available on this deployment.</span>'
    )
    rows = (
        f'{item("lmarena", "LMArena")} - Elo rankings are crowd preference votes, not a benchmark score.',
        f'{item("artificial_analysis", "Artificial Analysis")}{aa}',
        f'{item("openrouter", "OpenRouter")} - provider endpoint prices. Input rates are shown above; blended ordering uses 3 input tokens '
        "to 1 output token. Context and tool support are what OpenRouter lists for the same endpoint; we do not measure how well a model calls tools.",
        f'{item("deepswe", "DeepSWE / Datacurve")}{deepswe}',
        f'{item("first_party", "First-party model announcements")} - launch identity, date, and official links only; capability and price '
        "remain independent-source data.",
    )
    return f'<h2>Sources and attribution</h2><ul>{"".join(f"<li>{row}</li>" for row in rows)}</ul>'


# --- /models/compare ------------------------------------------------------------------


def money(value: Any) -> str:
    return f"${grouped(value, 6)}" if is_number(value) and value >= 0 else "Unknown"


def assumes_write_rate(rates: dict) -> bool:
    """``assumesWriteRate`` in web/model-comparison.mjs."""
    listed = lambda key: is_number(rates.get(key)) and rates[key] >= 0  # noqa: E731
    return listed("input") and listed("cache_read") and not listed("cache_write") and not listed("cache_write_1h")


def estimate(offer: dict | None, mix: dict, now: datetime | None) -> dict:
    """``estimateCost`` in web/model-comparison.mjs, for the mix the page opens with."""
    if not offer:
        return {"cost": None, "reason": "No matched provider price"}
    rates = dict(offer.get("rates") or {})
    for tier in offer.get("tiers") or []:
        if mix["promptTokens"] > tier["min_prompt_tokens"]:
            rates = dict(tier["rates"])
    fail = lambda reason: {"cost": None, "reason": reason, "rates": rates}  # noqa: E731
    checked = parse_time(offer.get("checked_at"))
    if checked is None or (now and now - checked > timedelta(days=1)):
        return fail("Price is over 24 hours old")
    if not is_number(offer.get("context_length")):
        return fail("Context limit is unknown")
    if mix["promptTokens"] > offer["context_length"]:
        return fail("Prompt exceeds this endpoint’s context limit")
    if (offer.get("request_usd") or 0) > 0:
        return fail("Additional per-request fee")
    read, write = mix["readPercent"] / 100, mix["writePercent"] / 100
    assumed = write > 0 and assumes_write_rate(rates)
    write_rate = rates.get("input") if assumed else rates.get("cache_write")
    if read > 0 and not is_number(rates.get("cache_read")):
        return fail("Cache-read rate is unknown")
    if write > 0 and not is_number(write_rate):
        return fail("Cache-write rate is unknown")
    if write > 0 and not assumed and offer.get("write_basis") != "replacement":
        return fail("Cache-write basis is unverified")
    cost = 0.0
    for count, rate, label in (
        (mix["inputTokens"] * max(0, 1 - read - write), rates.get("input"), "Input rate"),
        (mix["inputTokens"] * read, rates.get("cache_read"), "Cache-read rate"),
        (mix["inputTokens"] * write, write_rate, "Cache-write rate"),
        (mix["outputTokens"], rates.get("output"), "Output rate"),
    ):
        if count <= 1e-8:
            continue
        if not is_number(rate):
            return fail(f"{label} is unknown")
        cost += count * rate / 1e6
    return {"cost": cost, "reason": None, "rates": rates, "assumed": assumed}


def compare_blocks(artifact: dict) -> dict[str, str]:
    """The price table of every model, with the estimate for the mix the page opens with."""
    mix = artifact.get("agent_mix")
    groups = [g for g in _slug_groups([m for m in artifact.get("models") or [] if m.get("url_slug")])]
    if not mix or not groups:
        return {}
    checked = ((artifact.get("sources") or {}).get("openrouter") or {}).get("catalog_checked_at")
    rows = []
    for group in groups:
        # The last primary, else the first row, as compareModels picks.
        model = next((m for m in reversed(group) if m.get("primary")), group[0])
        found = estimate(model.get("pricing"), mix, parse_time(checked))
        score = model.get("aa_intelligence_index")
        rows.append({"model": model, "score": score, **found, "reason": "Awaiting benchmark score" if score is None else found["reason"]})
    paired = [r for r in rows if r["score"] is not None and r["cost"] is not None]
    for row in rows:
        row["frontier"] = row in paired and not any(
            q["cost"] <= row["cost"] and q["score"] >= row["score"] and (q["cost"] < row["cost"] or q["score"] > row["score"]) for q in paired
        )
    rows.sort(key=lambda r: (-(r["score"] if r["score"] is not None else -1), r["cost"] if r["cost"] is not None else float("inf")))

    def table_row(r: dict) -> str:
        m, offer = r["model"], r["model"].get("pricing") or {}
        rates = r.get("rates") or offer.get("rates") or {}

        def rate(key: str) -> str:
            if key.startswith("cache_write") and is_number(rates.get(key)) and offer.get("write_basis") != "replacement":
                return "Unverified"
            return money(rates.get(key))

        write = (
            f'<em>{money(rates["input"])}</em><small>Not listed. Assumed: input rate</small>'
            if assumes_write_rate(rates) else f'{rate("cache_write")}<small>{esc(offer.get("write_ttl") or "default")}</small>'
        )
        badge = ' · <span class="mc-badge">FRONTIER</span>' if r["frontier"] else ""
        reason = f'<small>{esc(r["reason"])}</small>' if r["reason"] else ""
        assumed = "<small>Assumed write rate</small>" if r.get("assumed") else ""
        return (
            f'<tr><td><a href="{_href(m)}" data-inspect="{esc(m["url_slug"])}">{esc(_name(m))}</a>'
            f'<small>{esc(offer.get("provider") or "No provider price")} · {esc(m.get("variant_label") or "standard")}{badge}</small></td>'
            f'<td>{"Pending" if r["score"] is None else fixed(r["score"], 1)}</td>'
            f'<td>{"Unavailable" if r["cost"] is None else money(r["cost"])}{reason}{assumed}</td>'
            f'<td>{rate("input")}</td><td>{rate("output")}</td><td>{rate("cache_read")}</td><td>{write}</td><td>{rate("cache_write_1h")}</td></tr>'
        )

    pending = sum(r["score"] is None for r in rows)
    assumed = sum(bool(r.get("assumed")) for r in paired)
    note = f" {assumed} of the comparable models list no cache-write rate, so the estimate assumes their input rate." if assumed else ""
    read, write = mix["readPercent"], mix["writePercent"]
    return {
        "compare-prices": "".join(map(table_row, rows)),
        "compare-mix": (
            f'{grouped(mix["inputTokens"])} input + {grouped(mix["outputTokens"])} output tokens; {read}% cache reads, {write}% cache writes, '
            f'{100 - read - write}% uncached. Prices below use the {grouped(mix["promptTokens"])}-token prompt tier.'
        ),
        "compare-coverage": (
            f'{len(paired)} comparable models · {sum(r["frontier"] for r in rows)} on the frontier · {pending} awaiting scores · '
            f"{len(rows) - pending - len(paired)} lack a usable price for this scenario.{note} All tracked models remain in the table."
        ),
        "compare-freshness": f'OpenRouter catalog checked: {short_day(checked)}. Benchmarks collected: {short_day(artifact.get("generated_at"))}.',
    }


# --- /storylines ------------------------------------------------------------------------


def _clip(value: Any, limit: int) -> str:
    text = str(value or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    return cut[: max(0, cut.rfind(" "))] + "…"


def _tone(value: Any) -> str:
    tone = str(value or "").lower()
    return tone if tone in TONES else "neutral"


def storylines_blocks(index: dict) -> dict[str, str]:
    """The tracked storylines. The script turns "Dec 24" into "yesterday"."""
    storylines = [sl for sl in (index or {}).get("storylines") or [] if isinstance(sl, dict) and sl.get("slug")]
    built = parse_time((index or {}).get("generated_at"))
    if built is None:
        return {}
    if not storylines:
        return {
            "storylines-meta": "No tracked storylines right now",
            "storylines": '<div class="state">No storylines are being tracked right now — check back after the next story develops.</div>',
        }

    def lifecycle(sl: dict, status: dict) -> tuple[str, str]:
        if str(status.get("tone") or "").lower() == "resolved":
            return "Resolved", "resolved"
        updated = parse_time(sl.get("last_updated"))
        age = (built - updated).days if updated else 99
        return next(((label, label.lower()) for days, label in ((3, "Active"), (10, "Tracking")) if age <= days), ("Quiet", "quiet"))

    def track(status: dict) -> str:
        parts = [p for p in status.get("track") or [] if isinstance(p, dict)]
        if not parts:
            return ""
        weights = [max(float(p.get("weight") or 0) or 1, 0.01) for p in parts]
        segments = "".join(
            f'<span class="sl-mini-seg tone-{_tone(p.get("tone"))}-bg" style="flex:{w / sum(weights):.4g}"'
            f' title="{esc(" · ".join(str(v) for v in (p.get("label"), p.get("detail")) if v))}"></span>'
            for p, w in zip(parts, weights)
        )
        return f'<div class="sl-mini-track" aria-label="State history">{segments}</div>'

    def card(sl: dict) -> str:
        editorial = sl.get("editorial") or {}
        status = editorial.get("status") or {}
        slug, label = esc(sl["slug"]), esc(sl.get("label") or sl["slug"])
        state, css = lifecycle(sl, status)
        updated = parse_time(sl.get("last_updated"))
        when = locales.format_date(locales.DEFAULT, "short", updated.date()) if updated else ""
        latest = _clip(editorial.get("whats_new") or sl.get("latest_title") or editorial.get("tldr"), 260)
        action = _clip(editorial.get("take_for_builders") or editorial.get("why_it_matters"), 180)
        return "".join((
            f'<article class="sl-card tone-{_tone(status.get("tone"))}"><div class="sl-card-head"><div class="sl-card-signal">',
            f'<span class="sl-card-dot"></span><span class="lifecycle {css}">{state}</span></div><span class="sl-updated">updated {when}</span></div>',
            f'<div class="sl-card-grid"><div class="sl-card-identity"><h2><a href="/storyline/{slug}" data-storyline-open="{slug}">{label}</a></h2>',
            f'<p class="sl-counts">{sl.get("item_count")} updates · {sl.get("source_count")} sources · {sl.get("day_count")} days</p>',
            f'<p class="current-state"><b>Current state</b><br>{esc(status["state"])}</p>' if status.get("state") else "",
            f'</div><div class="sl-card-copy"><p class="sl-card-label">Latest change</p><p class="latest-change">{esc(latest)}</p>',
            f'<p class="builder-impact"><b>Builder action:</b> {esc(action)}</p>' if action else "",
            f'</div></div><div class="sl-card-actions"><a class="view-link" href="/storyline/{slug}" data-storyline-open="{slug}">Open evidence trace →</a>',
            track(status),
            f'<button type="button" class="follow-btn" data-follow-slug="{slug}" data-last-updated="{esc(sl.get("last_updated") or "")}" aria-pressed="false">+ Follow this story</button>',
            "</div></article>",
        ))

    html = "".join((
        '<section class="sl-index-hero"><div><p class="sl-index-kicker">Continuity for fast-moving AI</p>',
        '<h2 class="sl-index-title">Stories do not end at launch.</h2></div>',
        '<p class="sl-index-intro">See what changed, where each thread stands, and what builders should do next—without rereading the news cycle.</p></section>',
        '<div class="list-tools"><p>Follow a trace to surface its next change on the Today page.</p>',
        '<div class="sl-filters" aria-label="Filter storylines"><button class="sl-filter" type="button" data-list-mode="all" aria-pressed="true">All</button>',
        '<button class="sl-filter" type="button" data-list-mode="following" aria-pressed="false">Following (0)</button></div></div>',
        f'<div class="sl-list">{"".join(map(card, storylines))}</div>',
    ))
    noun = "storyline" if len(storylines) == 1 else "storylines"
    return {"storylines-meta": f'{len(storylines)} tracked {noun} from the last {index.get("window_days") or 21} days', "storylines": html}


# --- All of them ----------------------------------------------------------------------------


def build(data_dir: Path, models: dict, storylines: dict | None) -> dict[str, dict[str, str]]:
    """Every seed region by language, markers included."""
    out = {code: playbook_blocks(data_dir, code) for code in render_home.page_locales("playbook")}
    out.setdefault(locales.DEFAULT, {}).update({**models_blocks(models), **compare_blocks(models), **storylines_blocks(storylines or {})})
    return {code: {name: render_home.seed(name, html) for name, html in blocks.items()} for code, blocks in out.items()}
