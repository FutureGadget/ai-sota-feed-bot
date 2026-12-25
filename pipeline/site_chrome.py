"""The header bar, the menu's destinations and the footer of every page.

This is the only place that says which links they hold and in what order.
``render_static_pages.py`` writes them into the pages it builds,
``render_home.py`` into the ``ui/templates/`` pages (``{{var:site_bar}}``,
``{{var:site_menu}}``, ``{{var:site_footer}}``) and, with :func:`refresh`, into
the hand-written shells in ``web/``. ``tests/test_site_chrome_pages.py`` names
any page that lacks one of them. Labels are keys of ``config/ui/<code>.json``.

Spec: ``docs/product-specs/mobile-site-chrome.md``.
"""

from __future__ import annotations

import html as htmllib
import re
from collections.abc import Callable

import locales

# Cache token of web/site-chrome.css and web/site-chrome.js.
ASSET_VERSION = "20261225-menu"

# English path -> this language's path, or the English one where that page
# does not exist (``render_home.localize``).
Link = Callable[[str], str]

HEADER = (("/", "nav.feed"), ("/daily", "nav.recaps"), ("/map", "nav.map"), ("/models", "nav.models"))
# Destination, label, description.
MENU_MAIN = (
    ("/", "nav.feed", "nav.desc.home"),
    ("/daily", "nav.recaps", "nav.desc.daily"),
    ("/map", "nav.map", "nav.desc.map"),
    ("/models", "nav.models", "nav.desc.models"),
)
MENU_MORE = (
    ("/playbook", "nav.playbook", "nav.desc.playbook"),
    ("/foundations", "nav.foundations", "nav.desc.foundations"),
    ("/storylines", "nav.storylines", "nav.desc.storylines"),
    ("/weekly", "nav.weekly", "nav.desc.weekly"),
    ("/subscribe", "nav.digest", "nav.desc.subscribe"),
)
FOOTER = (
    ("/", "nav.feed"),
    ("/daily", "nav.daily"),
    ("/weekly", "nav.weekly"),
    ("/map", "nav.map"),
    ("/playbook", "nav.playbook"),
    ("/foundations", "nav.foundations"),
    ("/models", "nav.models"),
    ("/storylines", "nav.storylines"),
    ("/skills", "nav.skills"),
    ("/community", "nav.community"),
    ("/voices", "nav.voices"),
    ("/updates", "nav.updates"),
    ("/rss.xml", "nav.rss"),
    ("/subscribe", "nav.digest"),
)
RECAPS = (("/daily", "nav.daily"), ("/weekly", "nav.weekly"))
# The home page's row "What are you trying to fix?" (pipeline/home_sections.py).
PROBLEMS_ANCHOR = "homeProblemsHead"

# Section -> the header link that stands for it. A section of its own (Skill
# Radar, Community, Voices) marks none.
HEADER_SECTION = {
    "/": "/",
    "/daily": "/daily",
    "/weekly": "/daily",
    "/map": "/map",
    "/playbook": "/map",
    "/foundations": "/map",
    "/models": "/models",
}


def _text(value: str) -> str:
    return htmllib.escape(value, quote=False)


def _attr(value: str) -> str:
    return htmllib.escape(value, quote=True)


def _current(marked: bool) -> str:
    return ' aria-current="page"' if marked else ""


def bar(lang: str, link: Link, section: str) -> str:
    """The site bar: brand, the four sections, Subscribe and the menu button."""
    ui = locales.ui(lang)
    here = HEADER_SECTION.get(section)
    links = "".join(
        f'\n          <a href="{link(path)}" data-site-bar-destination="{path}"{_current(path == here)}>'
        f'<span class="site-bar-nav-label">{_text(ui[key])}</span></a>'
        for path, key in HEADER
    )
    return f"""<div class="site-bar">
        <a class="site-brand" href="{link("/")}" aria-label="{_attr(ui["chrome.homeLabel"])}"><span class="site-brand-mark" aria-hidden="true"></span><span>LLM Digest</span></a>
        <nav class="site-bar-nav" aria-label="{_attr(ui["chrome.barNav"])}">{links}
        </nav>
        <div class="site-bar-actions">
          <a class="site-subscribe-action" href="{link("/subscribe")}" aria-label="{_attr(ui["chrome.subscribeLabel"])}" data-subscribe-channel="email" data-subscribe-placement="header"{_current(section == "/subscribe")}>{_text(ui["chrome.subscribe"])}</a>
          <button type="button" data-site-browse-open aria-haspopup="dialog" aria-expanded="false">{_text(ui["chrome.menu"])}</button>
        </div>
      </div>"""


def menu(lang: str, link: Link, section: str) -> str:
    """The menu's destinations: plain links without JavaScript, moved into the
    menu sheet by web/site-chrome.js. The four header sections come first."""
    ui = locales.ui(lang)
    named = {path for path, *_ in (*MENU_MAIN, *MENU_MORE)}
    here = section if section in named else HEADER_SECTION.get(section)

    def group(name: str, rows: tuple[tuple[str, str, str], ...]) -> str:
        links = "".join(
            f'\n          <a href="{link(path)}" data-site-destination="{path}"{_current(path == here)}'
            f'{_subscribe("browse") if path == "/subscribe" else ""}>'
            f'<span class="site-nav-text">{_text(ui[key])}</span><span class="site-nav-desc">{_text(ui[desc])}</span></a>'
            for path, key, desc in rows
        )
        return f'\n        <div class="site-nav-{name}">{links}\n        </div>'

    return (
        f'<nav class="site-nav-fallback" aria-label="{_attr(ui["chrome.menu"])}">'
        f'{group("main", MENU_MAIN)}{group("more", MENU_MORE)}\n      </nav>'
    )


def _subscribe(placement: str) -> str:
    return f' data-subscribe-channel="email" data-subscribe-placement="{placement}"'


def recap_switch(lang: str, link: Link, section: str) -> str:
    """Daily / Weekly on the recap pages, empty anywhere else."""
    if section not in dict(RECAPS):
        return ""
    ui = locales.ui(lang)
    links = "".join(f'<a href="{link(path)}"{_current(path == section)}>{_text(ui[key])}</a>' for path, key in RECAPS)
    return f'<nav class="site-recap-switch" aria-label="{_attr(ui["nav.recaps"])}">{links}</nav>'


def footer(lang: str, link: Link, *, home: bool = False) -> str:
    """The site footer. The home page's also holds its About and Shortcuts buttons."""
    ui = locales.ui(lang)
    links = "".join(
        f'\n          <li><a href="{link(path)}"{_subscribe("footer") if path == "/subscribe" else ""}>{_text(ui[key])}</a></li>'
        for path, key in FOOTER
    )
    links += f'\n          <li><a href="{link("/")}#{PROBLEMS_ANCHOR}">{_text(ui["problems.title"])}</a></li>'
    if home:
        links += "".join(
            f'\n          <li><button type="button" id="{ident}" aria-haspopup="dialog" aria-expanded="false">{_text(ui[key])}</button></li>'
            for ident, key in (("aboutToggle", "footer.about"), ("shortcutsToggle", "footer.shortcuts"))
        )
    return f"""<footer class="site-footer">
      <p>{_text(ui["footer.tagline"])}</p>
      <nav aria-label="{_attr(ui["footer.label"])}">
        <ul>{links}
        </ul>
      </nav>
    </footer>"""


# The parts by their markup, in their shape since 2026-11: refresh() also
# replaces the older parts of a page no run has rendered since they changed.
_BAR = re.compile(r'<div class="site-bar">.*?</button>\s*</div>\s*</div>', re.S)
_MENU = re.compile(r'(?:<nav class="site-recap-switch"[^>]*>.*?</nav>\s*)?<nav class="site-nav-fallback".*?</nav>', re.S)
_FOOTER = re.compile(r"<footer\b.*?</footer>", re.S)
_SECTION = re.compile(r'<header class="site-chrome" data-site-section="([^"]*)"')
_ASSET = re.compile(r"(/site-chrome\.(?:css|js)\?v=)[\w-]+")


def refresh(page: str, lang: str, link: Link) -> str:
    """``page`` with its bar, recap switch, menu and footer as they are now.

    Raises ``ValueError`` for a page that lacks one of them.
    """
    found = _SECTION.search(page)
    if found is None:
        raise ValueError('no <header class="site-chrome" data-site-section="...">')
    section = found.group(1)
    switch = recap_switch(lang, link, section)
    parts = (
        ("bar", _BAR, bar(lang, link, section)),
        ("menu", _MENU, (f"{switch}\n      " if switch else "") + menu(lang, link, section)),
        ("footer", _FOOTER, footer(lang, link)),
    )
    for name, pattern, current in parts:
        page, count = pattern.subn(lambda _match, current=current: current, page, count=1)
        if not count:
            raise ValueError(f"no site {name}")
    return _ASSET.sub(rf"\g<1>{ASSET_VERSION}", page)
