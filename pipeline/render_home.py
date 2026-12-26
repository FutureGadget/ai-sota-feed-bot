#!/usr/bin/env python3
"""Build the home, subscribe, offline and Playbook pages for every reader language.

``ui/templates/<page>.html`` (see ``PAGES``) is the only hand-edited source of
each page. This writes ``web/<page>.html`` and, for every other language in
``config/locales.json`` (the Playbook: every language with translated editions),
``web/<path_prefix>/<page>.html``. All of them are
committed (``web/`` is served as static files), so a template edit is only done
when the regenerated pages are committed with it; ``tests/test_home_template.py``
fails otherwise.

Text comes from ``config/ui/<code>.json`` (see ``docs/how-to/add-ui-text.md``).
The template marks it with tokens that this module substitutes:

``{{t:key}}``      the dictionary text, HTML-escaped
``{{json:key}}``   the dictionary text for use inside a JSON string
``{{href:/path}}`` the path in this language, where that page exists
``{{var:name}}``   a per-language value (``lang``, ``canonical``,
                   ``alternate_links``, ``language_switch``, ``ui_data``,
                   ``locale_query``, ``manifest_href``, ``source_names``,
                   ``source_bios``, ``mechanical_why``, and the chrome of
                   ``site_chrome.py``: ``site_bar``, ``site_menu``, ``site_footer``)

``source_names`` is the source slug -> ``display_name`` map from
``config/sources/*.yaml`` (``source_labels.source_names``), so the feed's script
names a source exactly as the static pages and the email do. The same map is
written to ``web/source-names.json`` for the hand-edited recap shells.
``source_bios`` is the slug -> ``bio`` map in the page's language
(``source_labels.source_bios``): the credential line an opinion card shows after
the X author's name.
``mechanical_why`` is ``config/mechanical_why.json``, the ranking diagnostics the
feed's script hides from a card's why line (``mechanical_why.py``).

It also owns the web app manifest of each language (:func:`manifest`), so an app
installed from a Korean page opens ``/ko/``. The shared fields live in
``config/webmanifest.json``; ``web/site.webmanifest`` and
``web/site-<code>.webmanifest`` are generated and sit in the ``web/`` root,
which ``scripts/build_site.py`` copies to the public root. Each lists the
install dialog screenshots of its language (``MANIFEST_SCREENSHOTS``, drawn into
``web/install/`` by ``scripts/make_install_screenshots.py``); their ``sizes`` and
``?v=`` are read from the files, so a redrawn image needs this run again.

Scripts read their text through ``t(key, vars)`` over ``window.UI.strings``;
only the keys a page's scripts name are embedded. Pages that
``render_static_pages.py`` builds have no embedded dictionary; for every
language but the default this writes ``web/ui-text-<code>.js`` (see
:func:`ui_text_script`), which those pages load before the shared scripts.

``render_static_pages.py`` calls :func:`write_pages` on every run, which is what
keeps the pages fresh in ``run_full.sh`` and ``scripts/build_site.py``. It can
also run alone after a template or dictionary edit::

    python3 pipeline/render_home.py            # rewrite the generated pages
    python3 pipeline/render_home.py --check    # exit 1 if any page is stale
"""

from __future__ import annotations

import argparse
import hashlib
import html as htmllib
import json
import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import locales  # noqa: E402
import mechanical_why  # noqa: E402
import site_chrome  # noqa: E402
import source_labels  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_DIR = ROOT / "ui" / "templates"
TEMPLATE_PATH = TEMPLATE_DIR / "index.html"
WEB_DIR = ROOT / "web"
SITE_URL = "https://www.llm-digest.com"
MANIFEST_BASE_PATH = ROOT / "config" / "webmanifest.json"


def seed_markers(name: str) -> tuple[str, str]:
    """The comments that open and close a page's generated region ``name``."""
    return f"<!-- {name}-seed:start -->", f"<!-- {name}-seed:end -->"


def seed(name: str, html: str) -> str:
    """``html`` as region ``name``, markers included."""
    start, end = seed_markers(name)
    return f"{start}{html}{end}"


# The crawler-visible feed snapshot lives between these markers inside
# ``<section id="list">``. ``render_static_pages.py`` owns its content (it
# changes with every feed run); the template only carries the empty region.
FEED_SEED_START, FEED_SEED_END = seed_markers("feed")
# The crawler-visible copy of the home sections, inside ``<section
# id="homeSections">``; ``home_sections.py`` writes it from the same payload as
# ``web/home-sections*.json``.
SECTIONS_SEED_START, SECTIONS_SEED_END = seed_markers("sections")
# Generated regions of the home page, by name. Like the feed snapshot, each is
# data: a template-only rebuild keeps what the page already has.
SEED_REGIONS = {name: seed_markers(name) for name in ("whats-new", "feed", "sections")}
# The same of every page that has them. ``page_seeds.py`` writes the content of
# the pages other than home.
PAGE_SEEDS = {
    "index": tuple(SEED_REGIONS),
    "playbook": ("playbook-meta", "playbook", "playbook-topics"),
    "models": ("models-meta", "models"),
    "models-compare": ("compare-mix", "compare-coverage", "compare-prices", "compare-freshness"),
    "storyline": ("storylines-meta", "storylines"),
}

class Page(NamedTuple):
    template: str
    output: str  # file under each language's directory
    path: str  # public path
    # A ``data/i18n/<code>/`` subdirectory the page needs in a non-default
    # language; without it the page exists only in the default language.
    needs_data: str | None = None


PAGES = {
    "index": Page("index.html", "index.html", "/"),
    "subscribe": Page("subscribe.html", "subscribe.html", "/subscribe"),
    # What the service worker (web/sw.js) shows when a page navigation has no
    # network. Self-contained, noindex, and never in the sitemap.
    "offline": Page("offline.html", "offline.html", "/offline"),
    # Draws /api/playbook over the edition in its HTML. In a language with no translated
    # editions it would show English cards under that language's chrome.
    "playbook": Page("playbook.html", "playbook.html", "/playbook", needs_data="playbook"),
}
I18N_DIR = ROOT / "data" / "i18n"


def page_locales(page: str) -> list[str]:
    """The languages a generated page is written in, default first."""
    needs = PAGES[page].needs_data
    return [
        code
        for code in locales.LOCALES
        if needs is None or code == locales.DEFAULT or (I18N_DIR / code / needs).is_dir()
    ]


def banner(page: str = "index") -> str:
    return (
        f"<!-- Generated by pipeline/render_home.py from ui/templates/{PAGES[page][0]}. "
        "Edit the template, not this file. -->"
    )


BANNER = banner()

_TOKEN = re.compile(r"\{\{(t|json|href|var):([^{}]+)\}\}")
_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script>", re.S)
_SCRIPT_SRC = re.compile(r"""\bsrc=["']([^"'?]+)""")
_LITERAL = re.compile(r"""(['"`])([A-Za-z][\w.]*)\1""")
_SLUG = re.compile(r"^[a-z0-9-]+$")

# English path -> file that must exist under the language's directory for the
# localized page to be linked. Every path here has a worker route. The pages
# in ``PAGES`` are linked wherever ``page_locales`` writes them.
LOCALIZED_PAGES = {
    "/daily": "daily/index.html",
    "/weekly": "weekly/index.html",
    "/community": "community/index.html",
}


def page_path(code: str, page: str = "index") -> str:
    """A generated page's public path in a language (``/ko/subscribe``)."""
    path = PAGES[page][2]
    prefix = locales.get(code).path_prefix
    return f"{prefix}/" if path == "/" else f"{prefix}{path}"


# Launcher shortcuts (long-press the Android app icon): ui key, English path.
MANIFEST_SHORTCUTS = (("nav.daily", "/daily"), ("nav.weekly", "/weekly"), ("nav.models", "/models"))

# Install dialog screenshots (Chrome on Android): file stem in web/install/, ui
# key of its label, which is also the headline the image draws. Drawn by
# scripts/make_install_screenshots.py. A deploy without push drops "push".
MANIFEST_SCREENSHOTS = (("home", "install.cardLead"), ("push", "install.shotPush"))
SCREENSHOT_DIR = WEB_DIR / "install"


def screenshot_path(stem: str, code: str) -> Path:
    return SCREENSHOT_DIR / f"{stem}-{code}.png"


def png_size(data: bytes) -> tuple[int, int]:
    """Width and height from a PNG's IHDR chunk, without an image library."""
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ValueError("not a PNG")
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def manifest_screenshots(code: str) -> list[dict]:
    """The install dialog's screenshots in one language, read from the files."""
    strings = locales.ui(code)
    shots = []
    for stem, key in MANIFEST_SCREENSHOTS:
        path = screenshot_path(stem, code)
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing; run python3 scripts/make_install_screenshots.py")
        data = path.read_bytes()
        width, height = png_size(data)
        shots.append(
            {
                "src": f"/install/{path.name}?v={hashlib.sha256(data).hexdigest()[:8]}",
                "sizes": f"{width}x{height}",
                "type": "image/png",
                "form_factor": "narrow",
                "label": strings[key],
            }
        )
    return shots


def manifest_href(code: str) -> str:
    """Public path of a language's web app manifest."""
    return "/site.webmanifest" if code == locales.DEFAULT else f"/site-{code}.webmanifest"


def manifest_path(code: str) -> Path:
    return WEB_DIR / manifest_href(code).lstrip("/")


def manifest(code: str) -> dict:
    """The web app manifest for one language.

    ``id`` and ``start_url`` are the language's root path. English keeps ``/``,
    the id Chrome already computed for existing installs.
    """
    root = page_path(code)
    strings = locales.ui(code)
    shortcuts = [
        {
            "name": strings[key],
            "url": localize(code, path),
            "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"}],
        }
        for key, path in MANIFEST_SHORTCUTS
    ]
    return {
        **json.loads(MANIFEST_BASE_PATH.read_text(encoding="utf-8")),
        "lang": code,
        "dir": "ltr",
        "description": locales.ui(code)["meta.description"],
        "id": root,
        "start_url": root,
        "shortcuts": shortcuts,
        "screenshots": manifest_screenshots(code),
    }


def _manifest_text(code: str) -> str:
    return json.dumps(manifest(code), ensure_ascii=False, indent=2) + "\n"


# The source name map for hand-edited pages that cannot take a template token
# (the web/daily.html and web/weekly.html fallback shells fetch it).
SOURCE_NAMES_PATH = WEB_DIR / "source-names.json"


def _data_files(seeds: Mapping[str, str] | None = None) -> dict[Path, str]:
    """Generated files that need no template: each language's manifest, the source
    names, the hand-written shells with their current chrome, and the UI text
    script of every language but the default."""
    files = {manifest_path(code): _manifest_text(code) for code in locales.LOCALES}
    files[SOURCE_NAMES_PATH] = json.dumps(source_labels.source_names(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    for name in SHELLS:
        files[WEB_DIR / f"{name}.html"] = render_shell(name, seeds)
    for code in locales.others(locales.DEFAULT):
        files[ui_text_path(code)] = ui_text_script(code)
    return files


# The shared scripts read their text through tr(), which uses a global t() where
# the page defines one. Pages built outside the templates (render_static_pages.py)
# have no embedded dictionary; in a language other than the default they load
# web/ui-text-<code>.js, which defines t() over the keys these scripts name.
SHARED_SCRIPTS = ("/site-chrome.js", "/nav-updates.js", "/subscribe-inline.js", "/watchlist.js")


def ui_text_path(code: str) -> Path:
    return WEB_DIR / f"ui-text-{code}.js"


def ui_text_script(code: str) -> str:
    """The dictionary script for ``code``: the same ``window.UI`` and
    ``t(key, vars)`` the templates embed, over the keys the shared scripts name."""
    loaded = "".join(f'<script src="{src}"></script>' for src in SHARED_SCRIPTS)
    data = _ui_data(code, locales.ui(code), loaded).replace("\n    ", "\n")
    return (
        f"// Generated by pipeline/render_home.py from config/ui/{code}.json. Edit the dictionary, not this file.\n"
        f"window.UI = {data};\n"
        "\n"
        "function t(key, vars) {\n"
        "  const text = Object.prototype.hasOwnProperty.call(window.UI.strings, key) ? window.UI.strings[key] : key;\n"
        "  return vars ? text.replace(/\\{(\\w+)\\}/g, (match, name) => (name in vars ? String(vars[name]) : match)) : text;\n"
        "}\n"
    )


def ui_text_src(code: str) -> str:
    """The versioned URL of a language's dictionary script (its content hash)."""
    digest = hashlib.sha256(ui_text_script(code).encode("utf-8")).hexdigest()[:10]
    return f"/ui-text-{code}.js?v={digest}"


def page_url(code: str, page: str = "index") -> str:
    """A generated page's public URL in a language."""
    return f"{SITE_URL}{page_path(code, page)}"


def localized_links(code: str) -> dict[str, str]:
    """English path -> path in ``code`` for every page that exists there.

    A link to a page the worker cannot route is a 404 with no fallback, so
    nothing is mapped on faith. The default language maps nothing.
    """
    if code == locales.DEFAULT:
        return {}
    prefix = locales.get(code).path_prefix
    root = WEB_DIR / prefix.lstrip("/")
    links = {page_path(locales.DEFAULT, page): page_path(code, page) for page in PAGES if page != "offline" and code in page_locales(page)}
    for path, rel in LOCALIZED_PAGES.items():
        if (root / rel).is_file():
            links[path] = f"{prefix}{path}"
    # Listed as names, not globbed as paths: this runs for every link on every
    # translated page, and Path globbing and sorting was 52 of the 66 seconds
    # those pages took to render.
    try:
        names = sorted(os.listdir(root / "storyline"))
    except (FileNotFoundError, NotADirectoryError):
        names = []
    for name in names:
        stem = name.removesuffix(".html")
        if name.endswith(".html") and _SLUG.match(stem):
            links[f"/storyline/{stem}"] = f"{prefix}/storyline/{stem}"
    return links


def localize(code: str, path: str) -> str:
    """``path`` in ``code`` when that page exists there, else the English path.

    Covers the pages in :func:`localized_links` and per-story pages, which are
    too many to list in ``window.UI``.
    """
    if code == locales.DEFAULT:
        return path
    mapped = localized_links(code).get(path)
    if mapped:
        return mapped
    if path.startswith("/story/"):
        return localized_path(code, path) or path
    return path


def localized_path(code: str, path: str, web_dir: Path = WEB_DIR) -> str | None:
    """``path`` in ``code`` when its generated page exists under ``web_dir``, else None.

    The generated file of ``/weekly/2026-W49`` in Korean is
    ``web/ko/weekly/2026-W49.html``; every such path has a worker route.
    """
    if code == locales.DEFAULT or not path.startswith("/") or ".." in path:
        return None
    prefix = locales.get(code).path_prefix
    page = Path(web_dir) / prefix.lstrip("/") / f"{path.strip('/')}.html"
    return f"{prefix}{path}" if page.is_file() else None


def _alternate_links(code: str, page: str = "index") -> str:
    rows = [
        f'  <link rel="alternate" hreflang="{c}" href="{page_url(c, page)}" />' for c in page_locales(page)
    ]
    rows.append(f'  <link rel="alternate" hreflang="x-default" href="{page_url(locales.DEFAULT, page)}" />')
    return "\n".join(rows)


def language_link(locale: str, href: str, label: str) -> str:
    """One link to this page in another language, for every page type.

    site-chrome.js lists it in the language menu, and offers it in the
    language suggestion with the sentence and link text it carries, written in
    that language (``language.offer``, ``language.read``).
    """
    ui = locales.ui(locale)
    offer, read = (htmllib.escape(text, quote=True) for text in (ui["language.offer"], ui["language.read"]))
    href, locale, label = (htmllib.escape(text, quote=True) for text in (href, locale, label))
    return (
        f'<a class="site-language-action" href="{href}"'
        f' data-language-link data-language-locale="{locale}" hidden'
        f' data-language-offer="{offer}" data-language-read="{read}"'
        f' aria-label="Read this page in {label}" title="Read in {label}">'
        f'<span class="ico ico-globe" aria-hidden="true"></span><span>{locale.upper()}</span></a>'
    )


def _language_switch(code: str, page: str = "index") -> str:
    """Links to this page in every other language (shown by site-chrome.js
    only to visitors whose browser prefers that language)."""
    return "\n        ".join(
        language_link(other, page_path(other, page), locales.get(other).label)
        for other in page_locales(page)
        if other != code
    )


# Scripts a loaded script imports on demand. Their text keys must reach the
# page's dictionary even though no <script src> names them.
LAZY_SCRIPTS = {"/site-chrome.js": ("reader-transfer.js", "install.js", "push.js")}


def script_text(html: str) -> str:
    """Every script a page runs: its inline scripts plus the local files it loads."""
    parts = []
    for attrs, body in _SCRIPT.findall(html):
        src = _SCRIPT_SRC.search(attrs)
        if src is None:
            parts.append(body)
        elif src.group(1).startswith("/"):
            file = WEB_DIR / src.group(1).lstrip("/")
            if file.is_file():
                parts.append(file.read_text(encoding="utf-8"))
            for lazy in LAZY_SCRIPTS.get(src.group(1), ()):
                parts.append((WEB_DIR / lazy).read_text(encoding="utf-8"))
    return "\n".join(parts)


def _ui_data(code: str, strings: Mapping[str, str], html: str) -> str:
    """``window.UI`` for the page: the strings its scripts name, plus link map."""
    named = {m.group(2) for m in _LITERAL.finditer(script_text(html))}
    data = {
        "locale": code,
        "defaultLocale": locales.DEFAULT,
        "strings": {key: strings[key] for key in sorted(named & strings.keys())},
        "links": localized_links(code),
    }
    text = json.dumps(data, ensure_ascii=False, indent=2).replace("</", "<\\/")
    return text.replace("\n", "\n    ")


def _script_map(data: Mapping[str, str]) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True)
    return text.replace("</", "<\\/").replace("\n", "\n    ")


def _text(strings: Mapping[str, str], key: str, code: str) -> str:
    try:
        return strings[key]
    except KeyError:
        raise KeyError(f"a ui/templates page uses '{key}' but config/ui/{code}.json has no such key") from None


def substitute(template: str, code: str, page: str = "index") -> str:
    """Replace every token in ``template`` with its ``code`` value."""
    strings = locales.ui(code)
    links = localized_links(code)
    link = lambda path: links.get(path, path)  # noqa: E731
    # Computed only for the tokens a template uses: the language switch reads
    # every other language's dictionary.
    values = {
        "lang": lambda: code,
        "canonical": lambda: page_url(code, page),
        "alternate_links": lambda: _alternate_links(code, page),
        "language_switch": lambda: _language_switch(code, page),
        "site_bar": lambda: site_chrome.bar(code, link, PAGES[page].path),
        "site_menu": lambda: site_chrome.menu(code, link, PAGES[page].path),
        "site_footer": lambda: site_chrome.footer(code, link, home=page == "index"),
        "locale_query": lambda: "" if code == locales.DEFAULT else f"?locale={code}",
        "manifest_href": lambda: manifest_href(code),
        "source_names": lambda: _script_map(source_labels.source_names()),
        "source_bios": lambda: _script_map(source_labels.source_bios(code)),
        "mechanical_why": lambda: json.dumps(mechanical_why.CONFIG, ensure_ascii=False).replace("</", "<\\/"),
    }

    def replace(match: re.Match[str]) -> str:
        kind, name = match.group(1), match.group(2)
        if kind == "t":
            return htmllib.escape(_text(strings, name, code), quote=True)
        if kind == "json":
            return json.dumps(_text(strings, name, code), ensure_ascii=False)[1:-1].replace("</", "<\\/")
        if kind == "href":
            return htmllib.escape(links.get(name, name), quote=True)
        if name == "ui_data":
            return match.group(0)  # needs the finished page, see below
        return values[name]()

    html = _TOKEN.sub(replace, template)
    return html.replace("{{var:ui_data}}", _ui_data(code, strings, html))


def output_path(code: str, page: str = "index") -> Path:
    """Where a language's generated page is served from."""
    return WEB_DIR / locales.get(code).path_prefix.lstrip("/") / PAGES[page][1]


def template_path(page: str = "index") -> Path:
    return TEMPLATE_DIR / PAGES[page][0]


def seed_region(html: str, name: str = "feed") -> str | None:
    """The marker-delimited region ``name`` of ``PAGE_SEEDS`` in ``html``, markers included."""
    start_marker, end_marker = seed_markers(name)
    start = html.find(start_marker)
    end = html.find(end_marker)
    if start == -1 or end == -1 or end < start:
        return None
    return html[start : end + len(end_marker)]


def _with_seed(html: str, name: str, block: str) -> str:
    region = seed_region(html, name)
    if region is None:
        raise ValueError(f"the page has no {name}-seed markers")
    return html.replace(region, block, 1)


def render(code: str, template: str, *, seeds: Mapping[str, str] | None = None, page: str = "index") -> str:
    """One language's page.

    ``seeds`` maps a ``PAGE_SEEDS`` name to its block (markers included): the
    feed snapshot from ``render_static_pages.py``, the sections copy from
    ``home_sections.py``, the Playbook from ``page_seeds.py``. A region with no block keeps what the generated file
    already has, so a template-only rebuild never blanks it.
    """
    html = substitute(template, code, page)
    if page in PAGE_SEEDS:
        path = output_path(code, page)
        current = path.read_text(encoding="utf-8") if path.is_file() else ""
        for name in PAGE_SEEDS[page]:
            block = (seeds or {}).get(name) or seed_region(current, name)
            if block is not None:
                html = _with_seed(html, name, block)
    head, sep, rest = html.partition("\n")
    return f"{head}\n{banner(page)}\n{rest}" if sep else html


# The hand-written pages in web/. Everything else in them is edited there; their
# bar, menu and footer come from site_chrome.py and their seeds from page_seeds.py.
SHELLS = ("daily", "weekly", "storyline", "voices", "updates", "reader-order", "models", "models-compare")


def render_shell(name: str, seeds: Mapping[str, str] | None = None) -> str:
    """A hand-written page with the current bar, menu and footer, and its
    ``PAGE_SEEDS`` regions from ``seeds``. A region with no block stays as it is."""
    html = (WEB_DIR / f"{name}.html").read_text(encoding="utf-8")
    try:
        for region in PAGE_SEEDS.get(name, ()):
            if (seeds or {}).get(region):
                html = _with_seed(html, region, seeds[region])
        return site_chrome.refresh(html, locales.DEFAULT, lambda path: path)
    except ValueError as error:
        raise ValueError(f"web/{name}.html: {error}") from None


def write_pages(seeds: Mapping[str, Mapping[str, str]] | None = None) -> list[Path]:
    """Write every page in every language; returns the paths that changed.

    ``seeds`` holds each language's page regions (see :func:`render`).
    """
    changed: list[Path] = []
    for path, text in _data_files((seeds or {}).get(locales.DEFAULT)).items():
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            changed.append(path)
    for page in PAGES:
        template = template_path(page).read_text(encoding="utf-8")
        for code in page_locales(page):
            path = output_path(code, page)
            html = render(code, template, seeds=(seeds or {}).get(code), page=page)
            if path.is_file() and path.read_text(encoding="utf-8") == html:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(html, encoding="utf-8")
            changed.append(path)
    return changed


def stale_pages() -> list[Path]:
    """Generated pages and data files that differ from what their source produces now.

    The feed snapshot is data, not template, so it is compared as committed.
    """
    stale = [
        path
        for path, text in _data_files().items()
        if not path.is_file() or path.read_text(encoding="utf-8") != text
    ]
    for page in PAGES:
        template = template_path(page).read_text(encoding="utf-8")
        for code in page_locales(page):
            path = output_path(code, page)
            if not path.is_file() or path.read_text(encoding="utf-8") != render(code, template, page=page):
                stale.append(path)
    return stale


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="exit 1 if a generated page is stale")
    args = ap.parse_args()
    if args.check:
        stale = stale_pages()
        for path in stale:
            print(f"stale: {path.relative_to(ROOT)}; run python3 pipeline/render_home.py", file=sys.stderr)
        return 1 if stale else 0
    for path in write_pages():
        print(f"wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
