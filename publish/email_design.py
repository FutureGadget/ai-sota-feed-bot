"""The look of every email: theme and type, inline styles, dark mode, and the
HTML pieces the digest and follow alerts share (document shell, header,
button, feedback pills, source line, footer) plus the plain-text part.

Colours and sizes come from ``config/email_theme.json``; ``api/subscribe.js``
reads the same file for the welcome email.
"""

from __future__ import annotations

import functools
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))
import locales  # noqa: E402
from publish.email_copy import _t  # noqa: E402


# Colour roles as (light, dark) and the type scale: config/email_theme.json.
# Light values go inline on every element, so a client that strips <style>
# still gets the whole light design; dark values reach the rest through the
# classes ``add_dark_classes`` adds.
_THEME_FILE = json.loads((ROOT / "config" / "email_theme.json").read_text(encoding="utf-8"))
THEME = {role: tuple(pair) for role, pair in _THEME_FILE["colors"].items()}
TYPE = _THEME_FILE["type"]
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


def table(rows: str, style: str = "") -> str:
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"'
        + (f' style="{style}"' if style else "")
        + f">{rows}</table>"
    )


def source_line(st: dict, src: str, feedback: str) -> str:
    """An item's source name, then its feedback pills, which wrap under it."""
    return (
        f'<div style="{st["meta"]}"><span style="display:inline-block;margin:8px 12px 0 0;vertical-align:middle">'
        f"{src}</span>{feedback}</div>"
    )


def keep_arrow(label: str) -> str:
    """Escape a link label and keep a trailing "→" on the line of its last word."""
    return html.escape(label).replace(" →", "&nbsp;→")


def feedback_url(cfg: dict, url: str, signal: str) -> str:
    """One-tap feedback deep link: lands on the feed with the item highlighted
    and ``?fb=<signal>``, which the client records as the same ``item_feedback``
    event the on-page buttons fire (synced into the auto-tune loop). No new
    endpoint — it reuses the existing share-landing ``?item=<url>`` path.
    """
    base = cfg["site_base"].rstrip("/")
    return f"{base}/?item={quote(url, safe='')}&fb={signal}&utm_source={cfg['utm_source']}"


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
