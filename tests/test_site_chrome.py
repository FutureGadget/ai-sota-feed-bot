from __future__ import annotations

import hashlib
import re
import unittest
from pathlib import Path

from pipeline import render_static_pages as render


ROOT = Path(__file__).resolve().parents[1]
SITE_CHROME_VERSION = render.SITE_CHROME_ASSET_VERSION
POSTHOG_CLIENT_VERSION = render.POSTHOG_CLIENT_ASSET_VERSION

SHELLS = (
    "index.html",
    "daily.html",
    "weekly.html",
    "storyline.html",
    "playbook.html",
    "voices.html",
    "subscribe.html",
    "models.html",
)
_RETIRED_OAT_SCRIPT_SHELLS = (
    "index.html",
    "daily.html",
    "weekly.html",
    "storyline.html",
    "playbook.html",
    "voices.html",
)
DESTINATIONS = (
    ("/", "Live feed"),
    ("/daily", "Daily recap"),
    ("/weekly", "Weekly recap"),
    ("/community", "Community"),
    ("/storylines", "Storylines"),
    ("/playbook", "Playbook"),
    ("/map", "Agent Know-How"),
    ("/foundations", "Foundations"),
    ("/models", "Model Radar"),
    ("/voices", "Voices"),
    ("/subscribe", "Email digest"),
)


def assert_destination_order(test: unittest.TestCase, html: str) -> None:
    positions = []
    for href, label in DESTINATIONS:
        marker = f'data-site-destination="{href}"'
        test.assertIn(marker, html, f"missing {label} destination")
        positions.append(html.index(marker))
    test.assertEqual(positions, sorted(positions))


class SiteChromeContractTest(unittest.TestCase):
    def test_oat_is_retired_and_every_shell_loads_the_ui_layer(self) -> None:
        # Oat was replaced by Tailwind + Basecoat (web/ui.css) on 2026-11-07.
        for asset in ("oat.min.css", "oat.min.js", "oat.LICENSE.txt"):
            self.assertFalse((ROOT / "web" / asset).exists(), f"retired asset still present: {asset}")
        render_src = (ROOT / "pipeline" / "render_static_pages.py").read_text(encoding="utf-8")
        # Every page in web/ and web/ko/, discovered rather than listed.
        # map.html and foundations.html are generated.
        # offline.html is self-contained on purpose: it must render with no network.
        generated = {"map.html", "foundations.html", "offline.html"}
        shells = [p for p in sorted((ROOT / "web").glob("*.html")) if p.name not in generated]
        shells += [p for p in sorted((ROOT / "web" / "ko").glob("*.html")) if p.name not in generated]
        for name, html in [*((str(p.relative_to(ROOT / "web")), p.read_text(encoding="utf-8")) for p in shells),
                           ("render_static_pages.py", render_src)]:
            with self.subTest(shell=name):
                self.assertNotIn("oat.min", html)
                self.assertNotIn("https://oat.ink/", html)
                self.assertIn('href="/ui.css?v=', html)

    def test_shared_assets_define_progressive_chrome(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        self.assertIn(".site-chrome", css)
        self.assertIn(".site-chrome-enhanced", css)
        self.assertIn("safe-area-inset-bottom", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertNotIn(".site-nav-fallback { overflow-x: auto", css)
        self.assertIn("showModal", js)
        self.assertIn("site-chrome-enhanced", js)
        self.assertIn("aria-current", js)

    def test_fallback_links_stay_out_of_layout_until_chrome_boots(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        # Scripted pages must not paint the open link grid and then collapse
        # it (a 0.35 layout shift on phones); no-JS pages keep the links.
        block = css.split("@media (scripting: enabled)", 1)[1].split("@keyframes", 1)[0]
        self.assertIn(
            "html:not(.site-chrome-enhanced):not(.site-chrome-static) .site-chrome .site-nav-fallback",
            block,
        )
        self.assertIn(".site-actions-fallback", block)
        self.assertIn("visibility: hidden", block)
        # The Precision rule gives the rows vertical padding; collapse it too,
        # or each hidden row still takes 11px and the page jumps 22px.
        self.assertIn("padding-block: 0;", block)
        # If the script never runs, the links come back on their own.
        self.assertIn("animation: site-chrome-fallback-reveal", block)
        self.assertIn("@keyframes site-chrome-fallback-reveal", css)
        # A browser that can't enhance shows the links immediately.
        self.assertIn('root.classList.add("site-chrome-static")', js)

    def test_floating_bar_waits_for_the_in_flow_bar_and_compacts_on_mobile(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        # The sentinel belongs after the original bar. A top-of-header sentinel
        # engages after a few pixels and overlays the still-visible page heading.
        self.assertIn("bar.after(spacer, sentinel)", js)
        self.assertIn("entry.boundingClientRect.top < 0", js)
        self.assertIn("spacer.style.height", js)
        self.assertIn("const refreshFixedSpacer", js)
        self.assertIn('window.addEventListener("resize", refreshFixedSpacer', js)

        # On phones the bar is one row in every language ("Подписаться" once
        # pushed the actions to a second row). The brand gives up its name,
        # whole, when it does not fit: the name wraps to a clipped second line
        # instead of being cut to "L...".
        phone = next(
            block.split("\n}\n", 1)[0]
            for block in css.split("@media (max-width: 640px) {")[1:]
            if "  .site-brand {" in block.split("\n}\n", 1)[0]
        )
        bar = phone.split("  .site-bar {", 1)[1].split("}", 1)[0]
        self.assertIn("flex-wrap: nowrap;", bar)
        brand = phone.split("  .site-brand {", 1)[1].split("}", 1)[0]
        for rule in ("flex: 0 1 auto;", "flex-wrap: wrap;", "min-width: 44px;", "height: 44px;", "overflow: hidden;"):
            self.assertIn(rule, brand)
        self.assertNotIn("text-overflow: ellipsis", phone)
        # At 480px and below the bar keeps Subscribe and the Desk only: the
        # theme button and the language menu move to the Desk, so the name
        # fits beside two actions in every language (Russian lost it under
        # about 420px with four).
        narrow = css.split("@media (max-width: 480px) {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn(
            "  .site-bar-actions > .site-theme-toggle,\n  .site-bar-actions > .site-language-menu {\n    display: none;",
            narrow,
        )
        self.assertIn("  .site-phone-settings {\n    display: flex;", narrow)
        self.assertNotIn("site-bar-fixed", narrow)

    def test_phone_desk_offers_the_theme_and_languages_the_bar_drops(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        # Hidden on wider screens, where both stay in the bar.
        self.assertIn(".site-phone-settings {\n  display: none;", css)
        # The Desk row toggles through the page's own theme button, so the
        # page's applyTheme and stored theme stay the one source of truth.
        self.assertIn("() => themeButton.click()", js)
        self.assertIn("observe(themeButton, { attributes: true, attributeFilter: [\"aria-label\"] })", js)
        self.assertIn('themeButton.getAttribute("aria-label")', js)
        # The same icon swap as the bar button.
        self.assertIn('html[data-theme="dark"] .site-phone-theme > .ico-moon', css)
        # Every language from the bar's menu, current one included, and a
        # chosen language is remembered as from the menu.
        self.assertIn('barLanguageMenu.querySelectorAll(".site-language-current, .site-language-option")', js)
        self.assertIn("rememberLanguage(linkLocale(copy))", js)
        # The row opens the Desk: under Settings, at the end, a reader
        # scrolled past every destination to change language. Install is
        # prepended after it, so it stays the Desk's first row where it shows.
        self.assertIn("if (phoneSettings.childElementCount) deskContent.prepend(phoneSettings);", js)
        self.assertLess(js.index("deskContent.prepend(phoneSettings)"), js.index("deskContent.prepend(installRow)"))
        self.assertNotIn("site-phone-settings-group", js + css)

    def test_fixed_bar_neither_covers_anchor_targets_nor_moves_the_page(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        # A jump to a section ("In 30 seconds", the map's areas) stopped with
        # its heading under the fixed bar.
        self.assertIn("\nhtml {\n  scroll-padding-top: var(--site-bar-fixed-height, 0px);\n}", css)
        self.assertIn('root.style.setProperty("--site-bar-fixed-height"', js)
        self.assertIn("publishFixedHeight();\n    window.addEventListener(\"resize\"", js)

        # Engaging the bar reads layout before either write. A read between the
        # spacer and the fixed class let scroll anchoring move the page 57px.
        fix_bar = js.split("const fixBar = () => {", 1)[1].split("};", 1)[0]
        last_read = max(fix_bar.index("bar.offsetHeight"), fix_bar.index("keepFlowColumn()"))
        first_write = min(fix_bar.index("spacer.style.height"), fix_bar.index('bar.classList.add("site-bar-fixed")'))
        self.assertLess(last_read, first_write)
        self.assertIn("if (engage) fixBar();", js)

    def test_every_hand_written_shell_uses_shared_chrome(self) -> None:
        for filename in SHELLS:
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn(f'href="/site-chrome.css?v={SITE_CHROME_VERSION}"', html)
                self.assertIn(f'src="/site-chrome.js?v={SITE_CHROME_VERSION}"', html)
                self.assertIn('class="site-chrome"', html)
                self.assertIn("data-site-browse-open", html)
                self.assertIn("Open Editor's Desk", html)
                self.assertIn('class="site-nav-fallback', html)
                self.assertIn('class="site-actions-fallback', html)
                assert_destination_order(self, html)

    def test_subscribe_is_visible_header_action(self) -> None:
        for filename in SHELLS:
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn('class="site-subscribe-action"', html)
                self.assertIn('data-subscribe-placement="header"', html)

    def test_update_indicators_are_the_shared_script_everywhere(self) -> None:
        # One copy of the freshness logic: every shell that shows indicators
        # loads /nav-updates.js instead of embedding a private fork of it.
        for filename in (
            "index.html",
            "daily.html",
            "weekly.html",
            "storyline.html",
            "playbook.html",
            "voices.html",
            "map.html",
            "foundations.html",
        ):
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn('src="/nav-updates.js', html)
                self.assertNotIn("ai_feed_seen_daily_v1", html)
        self.assertIn('src="/nav-updates.js', render.NAV_UPDATES_TAG)

    def test_posthog_page_view_init_is_shared_site_wide(self) -> None:
        for filename in (
            "index.html",
            "daily.html",
            "weekly.html",
            "storyline.html",
            "playbook.html",
            "voices.html",
            "subscribe.html",
            "map.html",
            "foundations.html",
        ):
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn(f'src="/posthog-client.js?v={POSTHOG_CLIENT_VERSION}"', html)
                self.assertNotIn("async function initClientConfig()", html)
                self.assertNotIn("posthog-array-js", html)

        js = (ROOT / "web" / "posthog-client.js").read_text(encoding="utf-8")
        self.assertIn("ai_feed_anon_user_id", js)
        self.assertIn("sdk.identify(anon)", js)
        # Standard $pageview capture is the single source of pageview telemetry.
        # The legacy manual page_view capture was removed because it duplicated
        # every $pageview (decision-log.md, 2026-07-13).
        self.assertIn("capture_pageview: 'history_change'", js)
        self.assertNotIn("captureLegacyPageView", js)
        self.assertNotIn("sdk.capture('page_view'", js)
        self.assertIn("capture('scroll_depth'", js)
        self.assertIn("startScrollDepthTracking()", js)
        self.assertIn("var thresholds = [25, 50, 75, 90, 100]", js)
        self.assertIn("autocapture: false", js)
        self.assertIn("person_profiles: 'identified_only'", js)
        self.assertIn('src="/posthog-client.js', render.POSTHOG_CLIENT_TAG)

    def test_update_indicator_script_keeps_core_invariants(self) -> None:
        js = (ROOT / "web" / "nav-updates.js").read_text(encoding="utf-8")
        # Decorates the semantic nav Editor's Desk adopts.
        self.assertIn("querySelectorAll('.site-nav-fallback a[href]')", js)
        # Identity and version state replaces lossy section-wide timestamps.
        self.assertIn("ai_feed_editorial_state_v2", js)
        self.assertIn("reader.markItemOpened(memory, items(), href)", js)
        self.assertNotIn("setItem(SEEN[cur]", js)
        self.assertIn("'/foundations': 'foundations'", js)

    def test_desk_discovery_supports_first_visits(self) -> None:
        js = (ROOT / "web" / "nav-updates.js").read_text(encoding="utf-8")
        self.assertIn("reader.initializeState(memory, items())", js)
        self.assertIn("viewAll", js)

    def test_updates_shell_does_not_load_editorial_styles_twice(self) -> None:
        html = (ROOT / "web" / "updates.html").read_text(encoding="utf-8")
        js = (ROOT / "web" / "nav-updates.js").read_text(encoding="utf-8")
        self.assertIn('href="/editorial-updates.css?v=20261205-glitch"', html)
        self.assertIn("document.querySelector('link[href^=\"/editorial-updates.css\"]')", js)

    def test_dynamic_archive_surfaces_keep_visible_direction_controls(self) -> None:
        for filename in ("daily.html", "weekly.html", "playbook.html"):
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn('class="site-context"', html)
                self.assertIn('id="archivePrev"', html)
                self.assertIn('id="archiveNext"', html)
                self.assertIn("configureDirection", html)

    def test_an_arrow_with_no_edition_beyond_reads_as_disabled(self) -> None:
        # The shells keep a hidden arrow in its grid slot. Before this rule the
        # latest Playbook showed a full-strength Next arrow that did nothing.
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        rule = re.search(r"\.site-context > a\[hidden\] \{([^}]*)\}", css)
        self.assertIsNotNone(rule)
        self.assertIn("pointer-events: none", rule.group(1))
        self.assertIn("opacity: 0.42", rule.group(1))
        for filename in ("daily.html", "weekly.html", "playbook.html", "ko/playbook.html"):
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertRegex(
                    html,
                    r"link\.hidden = true;\s*link\.removeAttribute\('href'\);\s*"
                    r"link\.removeAttribute\('aria-label'\);\s*"
                    r"link\.setAttribute\('aria-hidden', 'true'\);",
                )

    def test_client_rendered_shells_hold_the_fold_while_loading(self) -> None:
        # Without the reserve the footer paints under a one-line placeholder and
        # the first render shoves it off screen (CLS 0.53-0.74 measured).
        shells = {
            "storyline.html": "content",
            "models.html": "radar",
            "playbook.html": "edition",
            "ko/playbook.html": "edition",
        }
        for filename, section in shells.items():
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn("section:has(> .state-loading) { min-height:100vh; }", html)
                self.assertRegex(
                    html,
                    rf'<section id="{section}"[^>]*>\s*<div class="state state-loading"',
                )

    def test_generated_page_uses_shared_chrome(self) -> None:
        html = render.render_page(
            title="Test",
            description="Test",
            canonical="https://www.llm-digest.com/daily/2026-06-22",
            published=None,
            h1="AI Daily Recap",
            meta_line="15 articles · 5 categories",
            json_href="/api/daily?date=2026-06-22",
            archive=render.render_archive_select(
                [
                    ("/daily/2026-06-22", "2026-06-22"),
                    ("/daily/2026-06-21", "2026-06-21"),
                ],
                "/daily/2026-06-22",
                "Day",
            ),
            recap_title="Test",
            recap_range="",
            intro_html="",
            body_html="",
        )

        self.assertIn(f'href="/site-chrome.css?v={SITE_CHROME_VERSION}"', html)
        self.assertIn(f'src="/site-chrome.js?v={SITE_CHROME_VERSION}"', html)
        self.assertIn(f'src="/posthog-client.js?v={POSTHOG_CLIENT_VERSION}"', html)
        self.assertNotIn('src="/local-translate.js', html)

        self.assertIn('class="site-chrome"', html)
        self.assertIn('data-site-section="/daily"', html)
        self.assertIn('class="site-context"', html)
        self.assertIn('class="site-subscribe-action"', html)
        self.assertIn('data-subscribe-placement="header"', html)
        self.assertIn('href="/daily/2026-06-21"', html)
        self.assertIn('class="site-context-disabled"', html)
        assert_destination_order(self, html)

    def test_generated_model_detail_maps_to_model_radar(self) -> None:
        html = render.render_page(
            title="Test model",
            description="Test",
            canonical="https://www.llm-digest.com/models/test-model",
            published=None,
            h1="Test model",
            meta_line="Model details",
            json_href="",
            archive="",
            recap_title="Test model",
            recap_range="",
            intro_html="",
            body_html="",
        )

        self.assertIn('data-site-section="/models"', html)
        self.assertIn(
            'data-site-destination="/models" aria-current="page">Model Radar</a>',
            html,
        )
        assert_destination_order(self, html)

    def test_generated_page_can_emit_browser_matched_language_action(self) -> None:
        html = render.render_page(
            title="Test",
            description="Test",
            canonical="https://www.llm-digest.com/daily/2026-06-22",
            published=None,
            h1="AI Daily Recap",
            meta_line="15 articles · 5 categories",
            json_href="",
            archive="",
            recap_title="Test",
            recap_range="",
            intro_html="",
            body_html="",
            language_links=[("ko", "/ko/daily/2026-06-22", "Korean")],
        )

        self.assertIn('class="site-language-action"', html)
        self.assertIn('href="/ko/daily/2026-06-22"', html)
        self.assertIn('data-language-link data-language-locale="ko" hidden', html)
        self.assertIn('aria-label="Read this page in Korean"', html)

    def test_site_chrome_reveals_language_action_for_browser_locale(self) -> None:
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        self.assertIn('querySelectorAll("[data-language-link]")', js)
        self.assertIn("navigator.languages", js)
        self.assertIn("dataset.languageLocale", js)
        self.assertIn("lang.startsWith(`${locale}-`)", js)
        self.assertIn("link.hidden = !matches", js)
        # The enhanced bar gathers every language link into one menu.
        self.assertIn('menu.className = "site-language-menu site-bar-language-action"', js)
        self.assertIn("languageMenu(languageLinks, preferredLanguageLinks)", js)
        self.assertIn("browseButton.before(barLanguageMenu)", js)

    def test_detail_routes_map_to_parent_destinations(self) -> None:
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")
        for prefix in (
            "/daily/",
            "/weekly/",
            "/storyline/",
            "/topic/",
            "/foundations/",
            "/story/",
            "/playbook/",
            "/models/",
        ):
            self.assertIn(prefix, js)

    def test_editor_desk_dialog_groups_navigation_and_actions(self) -> None:
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")
        self.assertIn('["apply", tr("nav.group.apply", "Apply"), ["/playbook"]]', js)
        self.assertIn('["understand", tr("nav.group.understand", "Understand"), ["/map", "/foundations", "/models", "/skills"]]', js)
        self.assertIn("site-actions-group", js)
        self.assertIn('"Editor\'s Desk"', js)
        self.assertIn('querySelectorAll(":scope > a[data-site-destination]")', js)

    def test_every_site_destination_is_grouped_and_described(self) -> None:
        """A new nav destination must be added to the Editor's Desk map.

        `/skills` shipped as an ungrouped link with no description, so the dialog
        rendered it as a bare label at the bottom of the panel. Groups and
        descriptions are hardcoded in site-chrome.js; this test ties them to
        SITE_DESTINATIONS so the next page cannot repeat that.
        """
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")
        groups = js.split("const groups = [", 1)[1].split("];", 1)[0]
        descriptions = js.split("const descriptions = {", 1)[1].split("};", 1)[0]

        for href, label in render.SITE_DESTINATIONS:
            self.assertIn(f'"{href}"', groups, f"{label} is missing from the Editor's Desk groups")
            self.assertIn(f'"{href}":', descriptions, f"{label} has no Editor's Desk description")

        for href in re.findall(r'"(/[a-z0-9/-]*)"', groups):
            self.assertIn(
                href,
                {destination for destination, _ in render.SITE_DESTINATIONS},
                f"Editor's Desk groups an unknown destination: {href}",
            )

    def test_theme_toggle_is_compact_header_action_not_editor_desk_content(self) -> None:
        css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        js = (ROOT / "web" / "site-chrome.js").read_text(encoding="utf-8")

        self.assertIn('actions?.querySelector("#themeToggle")', js)
        self.assertIn('themeButton.classList.add("site-theme-toggle")', js)
        self.assertIn("browseButton.before(themeButton)", js)
        self.assertIn(".site-bar-actions > .site-theme-toggle", css)
        self.assertNotIn(".site-dialog #themeToggle", css)

        for filename in SHELLS:
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertIn('id="themeToggle"', html)
                self.assertIn('title="Toggle theme"', html)
                self.assertIn('<span class="ico ico-moon" aria-hidden="true"></span><span class="ico ico-sun" aria-hidden="true"></span></button>', html)
                self.assertNotIn("textContent = theme", html)
                self.assertNotIn("Use light theme", html)
                self.assertNotIn("Use dark theme", html)

    def test_live_translation_script_is_not_loaded(self) -> None:
        for filename in (
            "index.html",
            "daily.html",
            "weekly.html",
            "storyline.html",
            "playbook.html",
            "voices.html",
            "subscribe.html",
            "map.html",
            "foundations.html",
        ):
            with self.subTest(filename=filename):
                html = (ROOT / "web" / filename).read_text(encoding="utf-8")
                self.assertNotIn('src="/local-translate.js', html)
                self.assertNotIn("data-local-translate-surface", html)
                self.assertNotIn("data-translate-ui-slot", html)



THEMED_SOURCES = (
    "web/index.html",
    "web/ko/index.html",
    "web/daily.html",
    "web/weekly.html",
    "web/storyline.html",
    "ui/templates/playbook.html",
    "web/voices.html",
    "web/subscribe.html",
    "web/updates.html",
    "web/models.html",
    "web/models-compare.html",
    "web/model-comparison.css",
    "web/front-page.css",
    "ui/site.css",
    "pipeline/render_static_pages.py",
)
SHARED_TOKENS = ("bg", "card", "border", "separator", "accent", "on-accent", "muted", "fg", "signal", "warm", "brief-wash", "brief-ink")


def _theme_block(css: str, selector: str) -> dict[str, str]:
    body = css.split(selector + " {", 1)[1].split("}", 1)[0]
    tokens = {}
    for line in body.split(";"):
        line = re.sub(r"/\*.*?\*/", "", line, flags=re.S).strip()
        if line.startswith("--") and ":" in line:
            name, value = line.split(":", 1)
            tokens[name.strip()[2:]] = value.strip()
    return tokens


def _contrast(fg: str, bg: str) -> float:
    def lum(hex_color: str) -> float:
        h = hex_color.lstrip("#")
        c = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]

    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


PROFILE_SELECTORS = {
    "default": ":root,\n[lang]",
    "ru": "[lang]:lang(ru)",
    "ko": "[lang]:lang(ko)",
    "zh": "[lang]:lang(zh)",
}
PROFILE_TOKENS = ("tight", "lead", "lead-floor", "display-scale", "font-code")
KOREAN_FAMILIES = ("Pretendard", "Apple SD Gothic Neo", "Noto Sans KR", "Noto Sans CJK KR", "Malgun Gothic")
CHINESE_FAMILIES = ("PingFang", "Noto Sans TC", "Noto Sans CJK TC", "Microsoft JhengHei", "Hiragino")

# Every source the 2026-12-05 type sweep rewrote: page CSS, hand-edited
# shells, templates and the renderers' CSS strings.
TYPE_SOURCES = (
    "web/site-chrome.css",
    "web/front-page.css",
    "web/watchlist.css",
    "web/editorial-updates.css",
    "web/model-comparison.css",
    "ui/site.css",
    "ui/templates/index.html",
    "ui/templates/offline.html",
    "ui/templates/subscribe.html",
    "ui/templates/playbook.html",
    "web/daily.html",
    "web/weekly.html",
    "web/storyline.html",
    "web/voices.html",
    "web/updates.html",
    "web/models.html",
    "web/models-compare.html",
    "pipeline/render_static_pages.py",
    "pipeline/render_home.py",
    "pipeline/community.py",
)


def _profile_block(css: str, profile: str) -> dict[str, str]:
    return _theme_block(css, PROFILE_SELECTORS[profile])


def _px(value: str, unit: str) -> float:
    return float(value) * (16 if unit == "rem" else 1)


def _type_violations(text: str) -> list[str]:
    """Return every declaration that breaks the script-profile type rules."""
    found = []
    simple = r"(\d+\.?\d*|\.\d+)(rem|px)"
    for m in re.finditer(r"(?<![-\w])font-size:\s*" + simple + r"\b", text):
        size = _px(m.group(1), m.group(2))
        if 0 < size < 12:
            found.append(f"tiny {m.group(0)}")
        if size >= 28:
            found.append(f"display size without --display-scale {m.group(0)}")
    for m in re.finditer(r"(?<![-\w])font-size:\s*(clamp|min|max)\(", text):
        sizes = [_px(v, u) for v, u in re.findall(simple, text[m.end():m.end() + 80].split(";")[0])]
        if sizes and max(sizes) >= 28:
            found.append(f"display size without --display-scale {text[m.start():m.end() + 40]}")
    for m in re.finditer(r"\bfont:\s*(?:\d{3}\s+)?" + simple, text):
        if 0 < _px(m.group(1), m.group(2)) < 12:
            found.append(f"tiny {m.group(0)}")
    for m in re.finditer(r"\btext-\[" + simple + r"\]", text):
        if _px(m.group(1), m.group(2)) < 12:
            found.append(f"tiny {m.group(0)}")
    for m in re.finditer(r"letter-spacing:\s*-|\btracking-\[-", text):
        found.append(f"negative tracking without --tight {text[m.start():m.start() + 40]}")
    for m in re.finditer(r"line-height:\s*(\d*\.?\d+)(?=\s*[;}\"!\n])|\bleading-\[(\d*\.?\d+)\]", text):
        value = float(m.group(1) or m.group(2))
        if value < 1.7 and value != 1:
            found.append(f"unitless leading without --lead {m.group(0)}")
    return found


class ScriptProfileTest(unittest.TestCase):
    """Type adapts per writing system through tokens site-chrome.css owns."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        cls.profiles = {name: _profile_block(cls.css, name) for name in PROFILE_SELECTORS}

    def test_the_default_stack_names_no_cjk_family(self) -> None:
        # Naming a Korean face first drew 96% of zh-tw Han text in Apple SD
        # Gothic Neo. Without one, the OS picks a face by the element's lang.
        default = self.profiles["default"]
        for token in ("font-sans", "font-mono", "font-code"):
            for family in KOREAN_FAMILIES + CHINESE_FAMILIES:
                with self.subTest(token=token, family=family):
                    self.assertNotIn(family, default[token])

    def test_cjk_profiles_name_their_own_faces_only(self) -> None:
        for profile, own, other in (("ko", KOREAN_FAMILIES, CHINESE_FAMILIES), ("zh", CHINESE_FAMILIES, KOREAN_FAMILIES)):
            sans = self.profiles[profile]["font-sans"]
            with self.subTest(profile=profile):
                self.assertTrue(any(family in sans for family in own))
                self.assertFalse(any(family in sans for family in other))
                self.assertLess(sans.index("Geist"), min(sans.index(f) for f in own if f in sans))

    def test_labels_read_in_the_sans_face_and_code_stays_geist_mono(self) -> None:
        self.assertEqual(self.profiles["default"]["font-mono"], "var(--font-sans)")
        self.assertTrue(self.profiles["default"]["font-code"].startswith('"Geist Mono"'))
        for profile in ("ko", "zh"):
            with self.subTest(profile=profile):
                self.assertNotIn("font-mono", self.profiles[profile])
                self.assertNotIn("font-code", self.profiles[profile])

    def test_code_elements_never_use_the_label_face(self) -> None:
        rule = re.compile(r"(?:code|pre|kbd|samp)\s*\{[^}]*var\(--font-mono\)")
        for rel in TYPE_SOURCES + ("web/home-sections.css",):
            with self.subTest(source=rel):
                self.assertIsNone(rule.search((ROOT / rel).read_text(encoding="utf-8")))

    def test_numeric_tokens_are_the_identity_on_the_default_profile(self) -> None:
        default = self.profiles["default"]
        self.assertEqual(
            {name: default[name] for name in ("tight", "lead", "lead-floor", "display-scale")},
            {"tight": "1", "lead": "0", "lead-floor": "0", "display-scale": "1"},
        )

    def test_cjk_profiles_loosen_tracking_and_leading(self) -> None:
        for profile in ("ko", "zh"):
            tokens = self.profiles[profile]
            with self.subTest(profile=profile):
                self.assertLessEqual(float(tokens["tight"]), 0.3)
                self.assertGreater(float(tokens["lead"]), 0)
                self.assertGreaterEqual(float(tokens["lead-floor"]), 1.25)
                self.assertLess(float(tokens["display-scale"]), 1)

    def test_only_site_chrome_defines_the_profile_tokens(self) -> None:
        pattern = re.compile(r"--(?:%s)\s*:" % "|".join(re.escape(t) for t in PROFILE_TOKENS + ("font-sans", "font-mono", "font-display", "font-serif")))
        for rel in TYPE_SOURCES:
            if rel == "web/site-chrome.css":
                continue
            text = (ROOT / rel).read_text(encoding="utf-8")
            if rel == "ui/site.css":
                # Tailwind's @theme names the families so utilities exist;
                # site-chrome.css overrides the values outside any layer.
                text = re.sub(r"@theme \{.*?\n\}", "", text, flags=re.S)
            with self.subTest(source=rel):
                match = pattern.search(text)
                self.assertIsNone(match, match and text[match.start() - 60 : match.end() + 40])

    def test_korean_wraps_between_words_and_cjk_breaks_strictly(self) -> None:
        self.assertIn("word-break: keep-all", self.css.split("html:lang(ko) body {", 1)[1].split("}", 1)[0])
        strict = self.css.split("html:lang(ko) body,\nhtml:lang(zh) body {", 1)[1].split("}", 1)[0]
        self.assertIn("line-break: strict", strict)


class TypeScaleTest(unittest.TestCase):
    """No text under 12px, and type that adapts per script goes through tokens."""

    def test_checker_catches_each_rule(self) -> None:
        for bad in (
            ".a { font-size:.68rem; }",
            ".a { font-size: 11px; }",
            ".a { font: 600 .7rem/1 var(--font-mono); }",
            '<p class="text-[0.7rem]">',
            ".a { font-size:3rem; }",
            ".a { font-size:clamp(2rem,6vw,4rem); }",
            ".a { letter-spacing:-.02em; }",
            '<h2 class="tracking-[-0.02em]">',
            ".a { line-height:1.3; }",
            ".a { line-height:.94; }",
        ):
            with self.subTest(css=bad):
                self.assertTrue(_type_violations(bad))
        for good in (
            ".a { font-size:.75rem; line-height:1; letter-spacing:.08em; }",
            ".a { font-size:calc(3rem * var(--display-scale, 1)); line-height:max(.94, var(--lead-floor, 0)); }",
            ".a { letter-spacing:calc(-.02em * var(--tight, 1)); line-height:calc(1.3 + var(--lead, 0)); }",
            ".a { font-size:0.85em; line-height:1.8; }",
        ):
            with self.subTest(css=good):
                self.assertEqual(_type_violations(good), [])

    def test_swept_sources_follow_the_type_rules(self) -> None:
        for rel in TYPE_SOURCES:
            text = (ROOT / rel).read_text(encoding="utf-8")
            with self.subTest(source=rel):
                self.assertEqual(_type_violations(text), [])


class WebFontLoadingTest(unittest.TestCase):
    """Geist swapping in late must not reflow the page (storyline CLS 0.11)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")

    def _token(self, name: str) -> str:
        match = re.search(rf"--{name}:\s*([^;]+);", self.css)
        self.assertIsNotNone(match, name)
        return match.group(1)

    def test_font_tokens_put_a_metric_matched_fallback_after_geist(self) -> None:
        for profile in ("default", "ko", "zh"):
            with self.subTest(profile=profile):
                sans = _profile_block(self.css, profile)["font-sans"]
                self.assertTrue(sans.startswith('"Geist", "Geist Fallback",'))
        default = _profile_block(self.css, "default")
        for name in ("font-display", "font-serif"):
            self.assertEqual(default[name], "var(--font-sans)")
        self.assertTrue(default["font-code"].startswith('"Geist Mono", "Geist Mono Fallback",'))
        self.assertIn("monospace", default["font-code"])

    def test_fallback_faces_are_local_and_size_adjusted(self) -> None:
        for family in ("Geist Fallback", "Geist Mono Fallback"):
            with self.subTest(family=family):
                block = self.css.split(f'font-family: "{family}";', 1)[1].split("}", 1)[0]
                self.assertIn("src: local(", block)
                for descriptor in ("size-adjust", "ascent-override", "descent-override"):
                    self.assertIn(descriptor, block)

    def test_every_page_preloads_both_fonts_before_the_stylesheet(self) -> None:
        sources = {name: (ROOT / "web" / name).read_text(encoding="utf-8") for name in SHELLS}
        sources["ko/index.html"] = (ROOT / "web" / "ko" / "index.html").read_text(encoding="utf-8")
        sources["render template"] = Path(render.__file__).read_text(encoding="utf-8")
        for name, text in sources.items():
            stylesheet = text.index('href="/site-chrome.css')
            for font in ("Geist-Variable.woff2", "GeistMono-Variable.woff2"):
                with self.subTest(page=name, font=font):
                    tag = f'<link rel="preload" href="/fonts/{font}" as="font" type="font/woff2" crossorigin />'
                    self.assertIn(tag, text)
                    self.assertLess(text.index(tag), stylesheet)


class BroadsheetThemeTest(unittest.TestCase):
    """One palette and type system for every page, owned by site-chrome.css."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.css = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        cls.light = _theme_block(cls.css, ':root,\nhtml[data-theme="light"]')
        cls.dark = _theme_block(cls.css, 'html[data-theme="dark"]')

    def test_site_chrome_defines_both_themes_and_type(self) -> None:
        for token in SHARED_TOKENS:
            with self.subTest(token=token):
                self.assertIn(token, self.light)
                self.assertIn(token, self.dark)
        default = _profile_block(self.css, "default")
        for token in ("font-display", "font-serif", "font-sans", "font-mono", "font-code"):
            self.assertIn(token, default)

    def test_text_tokens_hold_contrast_in_both_themes(self) -> None:
        for name, theme in (("light", self.light), ("dark", self.dark)):
            for fg in ("fg", "muted", "accent", "brief-ink"):
                for bg in ("bg", "card", "brief-wash"):
                    with self.subTest(theme=name, fg=fg, bg=bg):
                        self.assertGreaterEqual(_contrast(theme[fg], theme[bg]), 4.5)

    def test_text_on_an_accent_fill_holds_contrast_in_both_themes(self) -> None:
        for name, theme in (("light", self.light), ("dark", self.dark)):
            with self.subTest(theme=name):
                self.assertGreaterEqual(_contrast(theme["on-accent"], theme["accent"]), 4.5)

    def test_accent_fills_set_their_text_with_on_accent(self) -> None:
        # White on the dark accent (#ff6369) measures 2.9:1; a literal colour
        # next to an accent fill is right in at most one theme.
        rule = re.compile(r"\{([^{}]*)\}")
        fill = re.compile(r"(?<![\w-])background(?:-color)?\s*:\s*var\(--accent\b")
        text_color = re.compile(r"(?<![\w-])color\s*:\s*([^;}\n]+)")
        sources = sorted(set(THEMED_SOURCES + TYPE_SOURCES))
        checked = 0
        for rel in sources:
            for body in rule.findall((ROOT / rel).read_text(encoding="utf-8")):
                if not fill.search(body):
                    continue
                for value in text_color.findall(body):
                    checked += 1
                    with self.subTest(source=rel, rule=" ".join(body.split())[:80]):
                        self.assertEqual(value.strip(), "var(--on-accent)")
        self.assertGreaterEqual(checked, 8, "the sweep found too few accent fills; the pattern drifted")
        site_css = (ROOT / "ui" / "site.css").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"--primary-foreground:\s*([^;]+);", site_css), ["var(--on-accent)"])

    def test_storyline_tone_text_holds_contrast_in_both_themes(self) -> None:
        css = render.STORYLINE_ARC_CSS

        def tones(selector: str) -> dict[str, str]:
            body = css.split(selector + "{", 1)[1].split("}", 1)[0]
            return dict(re.findall(r"--(t-[a-z]+):\s*(#[0-9a-f]{6})", body))

        themes = {
            "light": (tones(':root, html[data-theme="light"]'), self.light),
            "dark": (tones('html[data-theme="dark"]'), self.dark),
        }
        for name, (tones, palette) in themes.items():
            for tone in ("launch", "rising", "turn", "now", "resolved"):
                for bg in ("bg", "card", "brief-wash"):
                    with self.subTest(theme=name, tone=tone, bg=bg):
                        self.assertGreaterEqual(_contrast(tones[f"t-{tone}"], palette[bg]), 4.5)
        shell = (ROOT / "web" / "storyline.html").read_text(encoding="utf-8")
        for line in re.findall(r"--t-launch:[^\n]+\n[^\n]+", css):
            self.assertIn(line, shell, "web/storyline.html keeps the same tone hues")

    def test_separators_are_visible_and_quieter_than_text_in_both_themes(self) -> None:
        for name, theme in (("light", self.light), ("dark", self.dark)):
            for bg in ("bg", "card"):
                with self.subTest(theme=name, bg=bg):
                    separator = _contrast(theme["separator"], theme[bg])
                    self.assertGreaterEqual(separator, 2.5)
                    self.assertLess(separator, _contrast(theme["muted"], theme[bg]))

    def test_inline_separators_use_the_separator_token(self) -> None:
        # --border is a hairline colour; a "·" painted with it vanishes in dark mode.
        rule = re.compile(r"(?:\.sep|::before)\s*\{[^}]*\}")
        generated = ("web/map.html", "web/foundations.html")
        for rel in THEMED_SOURCES + generated:
            text = (ROOT / rel).read_text(encoding="utf-8")
            for match in rule.finditer(text):
                body = match.group(0)
                if ".sep" in body or 'content:"·"' in body:
                    with self.subTest(source=rel, rule=body[:60]):
                        self.assertNotIn("var(--border)", body)

    def test_the_reading_size_has_one_owner(self) -> None:
        # Every rem scales with :root in site-chrome.css; a page that sets its
        # own root size would read smaller than the rest of the site.
        self.assertIn(":root {\n  font-size: 106.25%;", self.css)
        for rel in THEMED_SOURCES:
            with self.subTest(source=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"(?:\bhtml|:root)\s*\{[^}]*?(?<![-\w])font-size", text))

    def test_page_titles_share_one_size(self) -> None:
        # Every editorial page title uses --title-size; no page brings back a
        # poster-size headline.
        for rel in THEMED_SOURCES:
            text = (ROOT / rel).read_text(encoding="utf-8")
            for match in re.finditer(r"clamp\([^;{}]*?([\d.]+)rem\)\s*\*\s*var\(--display-scale", text):
                before = text[: match.start()].rsplit("{", 1)[0].rsplit("}", 1)[-1]
                if ".feed-title" in before:
                    continue
                with self.subTest(source=rel, rule=match.group(0)):
                    self.assertLessEqual(float(match.group(1)), 3.0)

    def test_links_and_labels_hold_the_quiet_roles(self) -> None:
        self.assertEqual(self.light.get("link"), "var(--fg)")
        self.assertEqual(self.light.get("label"), "var(--muted)")

    def test_pages_do_not_redefine_shared_tokens(self) -> None:
        # A page-local --bg/--accent would silently fork the palette again.
        pattern = re.compile(r"--(?:%s)\s*:" % "|".join(re.escape(t) for t in SHARED_TOKENS))
        for rel in THEMED_SOURCES:
            with self.subTest(source=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIsNone(pattern.search(text), pattern.search(text) and text[pattern.search(text).start() - 80 : pattern.search(text).end() + 20])
                self.assertNotIn('"Avenir Next Condensed"', text)

    def test_browser_theme_color_follows_the_palette(self) -> None:
        # The mobile browser bar tints with <meta name="theme-color">.
        for rel in THEMED_SOURCES:
            if not rel.endswith((".html", ".py")):
                continue
            text = (ROOT / rel).read_text(encoding="utf-8")
            if 'name="theme-color"' not in text:
                continue
            with self.subTest(source=rel):
                self.assertIn(f'name="theme-color" content="{self.light["bg"]}" media="(prefers-color-scheme: light)"', text)
                self.assertIn(f'name="theme-color" content="{self.dark["bg"]}" media="(prefers-color-scheme: dark)"', text)

    def test_feeds_load_front_page_css_after_their_inline_styles(self) -> None:
        for rel in ("web/index.html", "web/ko/index.html"):
            with self.subTest(source=rel):
                head = (ROOT / rel).read_text(encoding="utf-8").split("</head>", 1)[0]
                self.assertIn("/front-page.css", head)
                self.assertGreater(head.index("/front-page.css"), head.rindex("</style>"))


if __name__ == "__main__":
    unittest.main()


class UiGlitchRegressionTest(unittest.TestCase):
    """Pins the 2026-11-07 screenshot sweep fixes (decision log)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.chrome = (ROOT / "web" / "site-chrome.css").read_text(encoding="utf-8")
        cls.front = (ROOT / "web" / "front-page.css").read_text(encoding="utf-8")

    def test_every_select_keeps_its_chevron(self) -> None:
        # Page rules use the `background` shorthand, which erases the chevron;
        # this longhand rule outranks them.
        block = self.chrome.split('html:not([data-ui-base="none"]) select:not([multiple]):not([size]) {', 1)[1].split("}", 1)[0]
        self.assertIn("background-image:", block)
        self.assertIn("padding-inline-end:", block)

    def test_weekly_recap_styles_the_explainer_video(self) -> None:
        self.assertIn(".video-frame", render.WEEKLY_RECAP_CSS)
        self.assertIn(".video-frame", render.DAILY_RECAP_CSS)

    def test_storyline_paragraph_rules_skip_the_labels(self) -> None:
        src = Path(render.__file__).read_text(encoding="utf-8")
        self.assertNotIn(".sl-latest p:last-child", src)
        self.assertIn(".sl-latest > p:last-child", src)

    def test_feed_modules_and_storyline_badge_on_phones(self) -> None:
        self.assertIn("#list > .onboard { margin:1rem 0; }", self.front)
        self.assertIn("a.badge-storyline { flex-basis:100%;", self.front)
        # A badge that wraps to the start of a line drops its dot into the
        # meta line's clipped leading slot.
        self.assertIn("clip-path:inset(-1rem -1rem -1rem var(--meta-sep))", self.front)

    def test_cta_note_clears_the_subscribe_button(self) -> None:
        self.assertIn(".subscribe-cta .subscribe-inline-note {\n  margin-top: 0.5rem;", self.chrome)

    def test_updates_theme_toggle_uses_the_shared_icons(self) -> None:
        html = (ROOT / "web" / "updates.html").read_text(encoding="utf-8")
        self.assertNotIn("◐", html)
        self.assertIn('class="ico ico-moon"', html)

    def test_feed_tabs_row_keeps_the_active_pill_off_its_rules(self) -> None:
        self.assertIn(".controls-bar { border-top:1px solid var(--border); padding-block:4px; }", self.front)
        self.assertIn(".controls-bar #searchToggle { border-radius:0; }", self.front)

    def test_desk_count_badge_relies_on_the_button_gap(self) -> None:
        block = self.chrome.split(".site-desk-count {", 1)[1].split("}", 1)[0]
        self.assertIn("margin-left: 0;", block)
        self.assertIn("border-radius: 4px;", block)

    def test_phone_desk_count_takes_no_room_in_the_bar(self) -> None:
        # The count arrives after load. Inline it widened the actions by 35px,
        # and on a 375px phone the brand gave up its name to make the room.
        phone = next(
            block.split("\n}\n", 1)[0]
            for block in self.chrome.split("@media (max-width: 640px) {")[1:]
            if "  .site-brand {" in block.split("\n}\n", 1)[0]
        )
        button = phone.split("  .site-chrome-enhanced [data-site-browse-open] {", 1)[1].split("}", 1)[0]
        self.assertIn("position: relative;", button)
        count = phone.split("  .site-desk-count {", 1)[1].split("}", 1)[0]
        self.assertIn("position: absolute;", count)


class AssetVersionTest(unittest.TestCase):
    """A script edit needs its ?v= bumped, or browsers keep the old copy.

    Covers every template and every hand-edited page (web/*.html and the
    per-language top-level pages), so a page missing from a hand-kept list
    cannot lag behind the constant.
    """

    VERSIONED = {
        "posthog-client.js": render.POSTHOG_CLIENT_ASSET_VERSION,
        "site-chrome.js": render.SITE_CHROME_ASSET_VERSION,
        "site-chrome.css": render.SITE_CHROME_ASSET_VERSION,
    }

    def pages(self) -> list[Path]:
        pages = sorted((ROOT / "ui" / "templates").glob("*.html"))
        pages += sorted((ROOT / "web").glob("*.html"))
        pages += sorted((ROOT / "web").glob("*/*.html"))
        return [page for page in pages if page.parent.name not in {"models", "skills", "community", "story", "storyline", "topic", "daily", "weekly", "foundations"}]

    def test_every_page_names_the_current_script_versions(self) -> None:
        checked = 0
        for page in self.pages():
            html = page.read_text(encoding="utf-8")
            for asset, version in self.VERSIONED.items():
                for found in re.findall(rf"/{re.escape(asset)}\?v=([\w-]+)", html):
                    checked += 1
                    self.assertEqual(found, version, f"{page.relative_to(ROOT)} loads {asset}?v={found}")
        self.assertGreater(checked, 40)
