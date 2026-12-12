from __future__ import annotations

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class PlaybookSurfaceTest(unittest.TestCase):
    """Structural guards for the redesigned /playbook surface.

    The Playbook's reader job is "what should I change in my agent?", so each
    entry is a change record with a SIGNAL -> APPLY -> EXPECTED spine where the
    APPLY block is the single dominant element. These assertions pin the visual
    contract so a future edit can't silently revert it to generic equal-weight
    cards or pill badges.
    """

    @classmethod
    def setUpClass(cls) -> None:
        # The template is the one source of every language's page; the English
        # page carries the text its script names in window.UI.
        cls.html = (ROOT / "ui" / "templates" / "playbook.html").read_text(encoding="utf-8")
        cls.english = (ROOT / "web" / "playbook.html").read_text(encoding="utf-8")
        cls.text = json.loads((ROOT / "config" / "ui" / "en.json").read_text(encoding="utf-8"))

    def test_uses_shared_broadsheet_tokens(self) -> None:
        # Broadsheet theme: palette and display face come from site-chrome.css.
        self.assertNotIn("--bg:", self.html)
        self.assertNotIn("--accent:", self.html)
        self.assertIn("/site-chrome.css", self.html)
        self.assertIn("var(--font-display)", self.html)
        self.assertIn("var(--font-mono)", self.html)  # Geist Mono utility labels

    def test_change_record_signature(self) -> None:
        # Records, not boxed cards; SIGNAL -> APPLY -> EXPECTED spine.
        self.assertIn('class="pb-record"', self.html)
        self.assertIn('class="pb-apply"', self.html)
        self.assertIn("${esc(t('playbook.signal'))}</span>", self.html)
        self.assertIn("${esc(t('playbook.apply'))}</span>", self.html)
        self.assertIn(">→ ${esc(t('playbook.expected'))}</span>", self.html)
        self.assertEqual(
            [self.text[f"playbook.{key}"] for key in ("signal", "apply", "expected")],
            ["Signal", "Apply", "Expected"],
        )

    def test_apply_is_the_dominant_block(self) -> None:
        # The Apply block carries the accent rule + wash + the largest body type.
        self.assertIn("border: 1px solid color-mix(in srgb, var(--apply-edge) 35%, var(--border))", self.html)
        self.assertIn("background:var(--apply-wash)", self.html)
        self.assertIn(".pb-apply p { margin:0; font-size:1.06rem;", self.html)
        # Apply text (1.06rem) is larger than the signal/expected text (.9375rem).
        self.assertIn(".pb-signal p { margin:0; font-size:.9375rem;", self.html)

    def test_effort_is_a_meter_not_a_colored_pill(self) -> None:
        self.assertIn("pb-eff-seg", self.html)
        # The old generic card/pill treatment must be gone.
        self.assertNotIn(".pcard", self.html)
        self.assertNotIn("effort-low", self.html)
        self.assertNotIn('class="badge area"', self.html)

    def test_finishable_framing(self) -> None:
        self.assertIn("worth making", self.english)
        self.assertIn("That's the edition", self.english)

    def test_preserves_api_archive_and_source_behavior(self) -> None:
        self.assertIn("/api/playbook", self.html)
        self.assertIn('id="archive"', self.html)
        self.assertIn('id="jsonLink"', self.html)
        self.assertIn('data-track="playbook-link"', self.html)
        # Source links open the primary article in a new, no-referrer tab.
        self.assertIn('target="_blank" rel="noopener"', self.html)

    def test_localhost_data_fallbacks_for_visual_qa(self) -> None:
        self.assertIn("'/data/playbook'", self.html)
        self.assertIn("`${DATA_DIR}/latest.json`", self.html)
        self.assertIn("`${DATA_DIR}/index.json`", self.html)
        self.assertIn("`${DATA_DIR}/${encodeURIComponent(date)}.json`", self.html)

    def test_preserves_nav_update_indicator(self) -> None:
        # Freshness/read-tracking logic is the shared script, not an inline fork.
        self.assertIn('src="/nav-updates.js', self.html)

    def test_quality_floor(self) -> None:
        # Visible keyboard focus, reduced motion, theme toggle, mascot opt-out.
        self.assertIn("outline:3px solid color-mix(in srgb,var(--accent) 50%,transparent)", self.html)
        self.assertIn("@media (prefers-reduced-motion:reduce)", self.html)
        self.assertIn('id="themeToggle"', self.html)
        self.assertIn("isLocalPreview", self.html)

    def test_no_oat_gray_hover_fill_on_nav(self) -> None:
        # Nav buttons keep a transparent fill on hover (no Oat default gray box).
        self.assertIn(
            'menu a[role="button"]:hover, .archive select:hover',
            self.html,
        )
        self.assertIn("border-color:var(--accent); color:var(--accent); background:transparent;", self.html)

    def test_skill_lab_is_retired(self) -> None:
        # The Agent Skill Lab pilot was removed on 2026-12-12.
        for page in (self.html, self.english):
            self.assertNotIn("/playbook/lab/", page)
            self.assertNotIn("?lab=", page)
            self.assertNotIn("skillLab", page)
            self.assertNotRegex(page, r"pb-lab(?![a-z])")


if __name__ == "__main__":
    unittest.main()
