from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _extract_js_function(source: str, name: str) -> str:
    """Pull a top-level `function name(...) {...}` block out of a <script>."""
    start = source.index(f"function {name}(")
    brace = source.index("{", start)
    depth = 0
    for i in range(brace, len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if depth == 0:
                return source[start : i + 1]
    raise AssertionError(f"unterminated function {name}")


def _ui_runtime(source: str) -> str:
    """The page's own t(), tHtml(), localHref(), localeParam() and embedded window.UI."""
    data = re.search(r"window\.UI = (\{.*?\n    \});", source, re.S)
    assert data, "the page embeds window.UI"
    functions = "\n".join(_extract_js_function(source, name) for name in ("t", "tHtml", "localHref", "localeParam"))
    return f"globalThis.window = globalThis;\nwindow.UI = {data.group(1)};\n{functions}\n"


def _run_node(script: str) -> str:
    result = subprocess.run(
        ["node", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


class LiveFeedSurfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")

    def test_feed_uses_ranked_finite_reading_hierarchy(self) -> None:
        # The masthead is the title plus one status line; no kicker or promise.
        hero = self.html.split('<section class="feed-hero">', 1)[1].split("</section>", 1)[0]
        self.assertIn('<h2 class="feed-title">The daily paper for AI engineers.</h2>', hero)
        self.assertIn('<p id="meta">', hero)
        self.assertNotIn("feed-kicker", hero)
        self.assertNotIn("feed-promise", hero)
        self.assertIn('class="rank-no"', self.html)
        self.assertIn("You're all caught up", self.html)
        self.assertEqual(self.html.count('id="meta"'), 1)

    def test_default_range_is_past_24h_at_every_site(self) -> None:
        # The finishable promise only holds if the default window can end, and
        # the default lives in six places that must agree - a mismatch either
        # writes Past 24h into every share URL or makes Last 7d unreachable.
        self.assertIn('<option value="1" selected>Past 24h</option>', self.html)
        self.assertNotIn('<option value="7" selected>', self.html)
        self.assertIn("let presetDaysState = '1';", self.html)
        self.assertIn("includes(presetDaysState) ? presetDaysState : '1'", self.html)
        self.assertIn("presetDaysState === '1'", self.html)
        self.assertIn("setDateRangeDays(valid ? days : 1)", self.html)
        self.assertIn("} else if (presetDaysState !== '1') {", self.html)
        self.assertNotIn("Number(presetDaysState || 7)", self.html)

    def test_catchup_band_is_collapsed_and_overflow_stays_visible(self) -> None:
        # The new-arrival band is opt-in so it cannot push the stable body
        # down, and cap-overflow stories continue below an explicit fold
        # instead of disappearing when a newer story arrives.
        self.assertIn('data-catchup-toggle="1"', self.html)
        self.assertIn('id="catchup-new-list"', self.html)
        self.assertIn('data-catchup-open=', self.html)
        self.assertIn('data-pool-toggle="1"', self.html)
        self.assertIn("t('pool.moreFrom', { range: where })", self.html)
        self.assertIn("beyond-cap-card", self.html)
        self.assertIn("beyond_cap", self.html)

    def test_empty_window_widens_once(self) -> None:
        # A quiet 24-hour window can still be empty; the homepage must not
        # answer that with an empty state.
        self.assertIn("let emptyWindowWidened = false;", self.html)
        self.assertIn("emptyWindowWidened = true;", self.html)
        self.assertIn("setDateRangeDays(3);", self.html)
        # It must not disarm the two paths that own their own widening: an
        # explicit range pick, and the share landing's 30d retry.
        self.assertIn("&& !pendingSharedItemUrl", self.html)
        self.assertIn(
            "emptyWindowWidened = true;\n        setDateRangeDays(e.target.value);", self.html
        )

    def test_clear_filters_restores_the_finishable_default_and_can_widen(self) -> None:
        self.assertIn(
            "setSelectedLabels(DEFAULT_SECTION_LABELS);\n          setDateRangeDays(1);",
            self.html,
        )
        self.assertIn(
            "searchQueryState = '';\n          emptyWindowWidened = false;",
            self.html,
        )

    def test_visible_section_counts_are_exposed_to_assistive_technology(self) -> None:
        self.assertNotIn("span.setAttribute('aria-hidden', 'true');", self.html)

    def test_section_and_saved_tabs_have_an_initial_pressed_state(self) -> None:
        buttons = re.findall(r'<button[^>]+(?:data-section="[^"]*"|id="savedTab")[^>]*>', self.html)
        self.assertEqual(len(buttons), 8)
        self.assertTrue(all('aria-pressed=' in button for button in buttons))
        brief = next(button for button in buttons if 'data-section="brief"' in button)
        self.assertIn('aria-pressed="true"', brief)
        self.assertTrue(
            all('aria-pressed="false"' in button for button in buttons if button != brief)
        )

    def test_rank_climb_context_is_available_to_assistive_technology(self) -> None:
        self.assertIn("const climbingLabel = isClimbing", self.html)
        self.assertIn("const rankLabel = rank === null ? '' : `${t('card.rank', { rank })}${climbingLabel}`;", self.html)
        self.assertEqual(self.html.count('aria-label="${esc(rankLabel)}"'), 2)

    def test_list_rewrites_restore_focus_with_ordered_fallbacks(self) -> None:
        self.assertIn("function captureListFocus(list)", self.html)
        self.assertIn("function restoreListFocus(list, snapshot, fallback)", self.html)
        self.assertIn("const focusSnapshot = captureListFocus(list);", self.html)
        self.assertGreaterEqual(
            self.html.count("restoreListFocus(list, focusSnapshot"),
            3,
        )
        self.assertIn("snapshot.cardIndex", self.html)
        self.assertIn("snapshot.controlSelector", self.html)

    def test_feed_promos_compose_independently_of_response_order(self) -> None:
        updates = (ROOT / "web" / "nav-updates.js").read_text(encoding="utf-8")
        self.assertIn("[data-editorial-catchup]", updates)
        self.assertIn("var target = combined || anchor", updates)
        self.assertIn("<div data-editorial-catchup></div>", self.html)
        self.assertIn("window.llmDigestUpdates?.renderFeed?.()", self.html)
        self.assertNotIn("promoOwner", updates)
        self.assertNotIn("promoOwner", self.html)

    def test_list_status_is_announced_from_every_render_path(self) -> None:
        # #list is not a live region any more, so each path that rewrites it
        # has to report through #feedStatus or the change is never announced.
        self.assertIn('<p id="feedStatus" class="visually-hidden" role="status">', self.html)
        self.assertIn("function setFeedStatus(text)", self.html)
        self.assertNotIn('id="list" aria-live', self.html)
        # Feed render, saved view, and the fetch-failure path each report.
        for anchor in (
            "setFeedStatus(countText);\n      syncSectionTabs();",
            "document.getElementById('meta').textContent = countText;\n      setFeedStatus(countText);",
            "setFeedStatus(t('feed.unavailableStatus'));",
        ):
            with self.subTest(anchor=anchor[:40]):
                self.assertIn(anchor, self.html)

    def test_action_button_hit_areas_do_not_overlap(self) -> None:
        # The ::after halos are invisible: if they overlap, the later sibling
        # silently steals taps aimed at the earlier one.
        halo = re.search(
            r"\.save-btn::after,\s*\.share-btn::after,\s*\.hide-btn::after \{[^}]*inset: -([\d.]+)rem;",
            self.html,
        )
        self.assertIsNotNone(halo)
        gap = re.search(r"\.card-actions \{[^}]*gap: ([\d.]+)rem;", self.html)
        self.assertIsNotNone(gap)
        self.assertGreaterEqual(float(gap.group(1)), 2 * float(halo.group(1)))

    def test_local_preview_falls_back_to_processed_feed(self) -> None:
        self.assertIn("'/data/processed/latest.json'", self.html)
        self.assertIn("Array.isArray(data)", self.html)

    def test_mechanical_ranking_copy_is_not_editorial_context(self) -> None:
        self.assertIn("/^Matches feed focus:/i.test(why)", self.html)
        self.assertIn(".trust-banner[hidden]", self.html)

    def test_front_page_roles_follow_rank(self) -> None:
        role = _extract_js_function(self.html, "frontPageRole")
        script = f"""
          const FRONT_PAGE_STORIES = 5;
          {role}
          console.log([0, 1, 2, 3, 4, 5, 9].map(frontPageRole).join(','));
        """
        self.assertEqual(_run_node(script), "lead,second,second,second,second,,")

    def test_front_page_only_on_the_unsearched_brief(self) -> None:
        render = _extract_js_function(self.html, "renderFeedList")
        self.assertIn("const frontPage = !q\n          && activeSection() === 'brief'", render)
        self.assertIn("&& capCompliant >= FRONT_PAGE_MIN_STORIES;", render)
        self.assertIn("const capCompliant = overflowCount > 0 ? overflowStart : visible.length;", render)
        self.assertIn("frontPage: frontPage && i < capCompliant ? frontPageRole(i) : ''", render)
        self.assertIn("const FRONT_PAGE_MIN_STORIES = 4;", self.html)
        self.assertIn("const FRONT_PAGE_STORIES = 5;", self.html)
        # Companions never split the full five-story front page or its heading.
        self.assertIn("const companionAfter = Math.min(capCompliant, FRONT_PAGE_STORIES + 3);", render)
        self.assertIn("insert.after = Math.max(Number(insert.after) || 0, companionAfter);", render)
        self.assertIn("html: frontPageRuleHtml(restOfBrief)", render)

    def test_front_page_lead_has_a_standfirst(self) -> None:
        css = (ROOT / "web" / "front-page.css").read_text(encoding="utf-8")
        self.assertNotIn("text-transform:uppercase", css)  # Precision: sentence case
        self.assertIn("function leadExcerpt(it)", self.html)
        # The English excerpt is the fallback standfirst, never under a translated
        # headline, and never for an opinion (tests/test_feed_opinion_card.mjs).
        self.assertIn("if (!summaryRaw && frontPage === 'lead' && !isOpinion && !(it.i18n && it.i18n.translated)) summaryRaw = leadExcerpt(it);", self.html)
        self.assertIn("const FRONT_PAGE_CATEGORY_LABELS = {", self.html)
        clean = _extract_js_function(self.html, "cleanText")
        keywords = _extract_js_function(self.html, "looksLikeKeywordList")
        debris = _extract_js_function(self.html, "stripExcerptDebris")
        lead = _extract_js_function(self.html, "leadExcerpt")
        script = f"""
          {clean}
          {keywords}
          {debris}
          {lead}
          console.log(leadExcerpt({{content_excerpt: 'A design skill for Claude Code, Codex, Cursor and OpenCode that refuses to look AI-generated. usehallmark.com and more.'}}));
        """
        self.assertEqual(
            _run_node(script),
            "A design skill for Claude Code, Codex, Cursor and OpenCode that refuses to look AI-generated.",
        )

    def test_front_page_cards_stay_direct_list_children(self) -> None:
        # Selection, swipe and focus restore all query `#list > article`, so
        # the front page is a CSS reflow of ordinary cards, never a wrapper.
        # Slice by position: the destructured signature defeats the brace
        # matcher in _extract_js_function.
        card = self.html.split("function cardHtml(", 1)[1].split("function matchesQuery(", 1)[0]
        self.assertIn("frontPage ? `fp-${frontPage}` : ''", card)
        self.assertIn('class="fp-kicker"', card)
        css = (ROOT / "web" / "front-page.css").read_text(encoding="utf-8")
        self.assertIn("#list:has(> article.fp-lead) { display:flow-root; min-width:0; }", css)

    def test_story_cards_are_a_headline_and_one_source_line(self) -> None:
        card = self.html.split("function cardHtml(", 1)[1].split("function matchesQuery(", 1)[0]
        # Only the lead story and opinions carry their summary; thumbnails are gone.
        self.assertIn("const summaryClass = frontPage === 'lead' ? 'why' : isOpinion ? 'opinion-summary' : '';", card)
        self.assertIn("${summary && summaryClass ? `<p class=\"${summaryClass}\"${enAttr}>${summary}</p>` : ''}", card)
        self.assertNotIn('class="thumb"', card)
        # Save stays one tap away; everything else sits in the card's "⋯" panel.
        more = card.split('<details class="card-more">', 1)[1].split("</details>", 1)[0]
        for marker in ("data-share-id", "data-hide-id", 'class="fb-row', "matters", "card.alsoCovered", "badge-boost"):
            with self.subTest(marker=marker):
                self.assertIn(marker, more)
        before_more = card.split('<details class="card-more">', 1)[0]
        self.assertIn("data-save-id", before_more)
        self.assertNotIn("data-share-id", before_more)
        # The panel closes on outside click and Escape, one open at a time.
        panels = _extract_js_function(self.html, "initCardMorePanels")
        self.assertIn("e.key !== 'Escape'", panels)
        self.assertIn("if (!d.contains(e.target)) d.open = false;", panels)
        self.assertIn("initCardMorePanels();", self.html)

    def test_default_brief_shows_no_filter_chips(self) -> None:
        chips = _extract_js_function(self.html, "renderSelectedLabelsChips")
        self.assertIn("if (sameLabels(labels, DEFAULT_SECTION_LABELS)) {", chips)
        css = (ROOT / "web" / "front-page.css").read_text(encoding="utf-8")
        self.assertIn(".selected-labels:empty { display:none; }", css)

    def test_feed_has_responsive_and_reduced_motion_rules(self) -> None:
        self.assertIn("@media (max-width:640px)", self.html)
        self.assertIn("prefers-reduced-motion", self.html)

    def test_editor_desk_playbook_inserts_match_source_urls(self) -> None:
        self.assertIn("function playbookCardForItem(it)", self.html)
        self.assertIn("normStorylineUrl(card?.source_url) === url", self.html)
        self.assertNotIn("playbookSources[itemKey(it)]", self.html)

    def test_skill_lab_editor_desk_load_is_fail_soft(self) -> None:
        self.assertIn("/api/playbook?lab=latest", self.html)
        self.assertIn("function ensureSkillLabData()", self.html)
        core_loader = _extract_js_function(self.html, "ensureEditorDeskData")
        self.assertNotIn("lab=latest", core_loader)
        self.assertIn("editorDeskData.skillLab = response.ok && skillLab && typeof skillLab === 'object'", self.html)
        self.assertIn(".catch(() => null)", self.html)
        self.assertIn("editorDeskData?.skillLab", self.html)

    def test_skill_lab_promotion_has_strict_reader_and_view_gates(self) -> None:
        self.assertIn("function skillLabPromoEligible()", self.html)
        eligibility = _extract_js_function(self.html, "skillLabPromoEligible")
        self.assertIn("activeSection() !== 'brief'", eligibility)
        self.assertIn("viewState !== 'feed'", eligibility)
        self.assertIn("searchQueryState.trim()", eligibility)
        self.assertIn("!isOnboardingDone()", eligibility)
        self.assertIn("!isSubscribeNudgeDone()", eligibility)
        self.assertIn("featured_until", eligibility)
        self.assertIn("isSkillLabPromoSeen", eligibility)

    def test_skill_lab_consumes_existing_editor_desk_budget(self) -> None:
        inserts = _extract_js_function(self.html, "editorDeskInserts")
        self.assertIn("skillLabPromoEligible()", inserts)
        self.assertIn("visible.length >= 4", inserts)
        self.assertIn("after: 5", inserts)
        self.assertIn("genericInsertUsed = true", inserts)
        self.assertIn("if (!genericInsertUsed && playbookMatch)", inserts)
        self.assertIn("if (!genericInsertUsed && upd", inserts)
        self.assertIn(".slice(0, 2)", inserts)

    def test_skill_lab_promotion_dismissal_retires_and_open_is_attributed(self) -> None:
        self.assertIn("SKILL_LAB_PROMO_SEEN_PREFIX", self.html)
        self.assertIn("localStorage.setItem(SKILL_LAB_PROMO_SEEN_PREFIX + id, '1')", self.html)
        self.assertIn("markSkillLabPromoSeen(editorDismiss.dataset.skillLabPromo)", self.html)
        self.assertIn("?ref=feed_insert", self.html)
        self.assertNotIn("posthogCapture('skill_lab_open'", self.html)
        self.assertIn("window.addEventListener('pageshow'", self.html)
        self.assertIn("event.persisted", self.html)
        self.assertIn("isSkillLabPromoSeen(id)", self.html)

    def test_skill_lab_feed_impression_is_visibility_based_and_once_per_id(self) -> None:
        self.assertIn("function observeSkillLabFeedPromo()", self.html)
        self.assertIn("IntersectionObserver", self.html)
        self.assertIn("skillLabFeedViews.has(id)", self.html)
        self.assertIn("skillLabMeetsVisibility(entries, SKILL_LAB_PROMO_VIEW_THRESHOLD)", self.html)
        self.assertIn("skill_lab_feature_view", self.html)
        self.assertIn("placement: 'feed_insert'", self.html)

    def test_skill_lab_feed_actions_have_touch_size_floor(self) -> None:
        self.assertIn(
            ".editor-desk[data-skill-lab-promo] .editor-desk-actions a",
            self.html,
        )
        self.assertIn(
            ".editor-desk[data-skill-lab-promo] .catchup-dismiss",
            self.html,
        )

    def test_fresh_editorial_updates_stay_in_the_feed_reading_column(self) -> None:
        """The freshness strip must not become a third item in the wide rail."""
        updates = (ROOT / "web" / "nav-updates.js").read_text(encoding="utf-8")
        self.assertIn('id="freshUpdates" class="fresh-updates"', self.html)
        self.assertIn('class="feed-column"', self.html)
        self.assertIn("target.appendChild(el);", updates)
        self.assertNotIn("parent.insertBefore(strip, anchor);", updates)

    def test_fresh_updates_wrapper_cannot_widen_the_feed_grid_track(self) -> None:
        """The strip is an unwrappable flex row inside a grid item.

        Without an explicit min-width:0 the wrapper keeps a grid item's default
        min-width:auto, so its min-content width (the whole unwrapped row)
        floors the auto track and drags #list and every article past the
        viewport, where main's overflow-x:clip hides them instead of scrolling.
        """
        self.assertIn(".feed-column { display:grid;", self.html)
        self.assertIn(".fresh-updates { min-width:0; }", self.html)

    def test_editorial_rows_clamp_to_their_container(self) -> None:
        css = (ROOT / "web" / "editorial-updates.css").read_text(encoding="utf-8")
        self.assertIn("min-width:0; max-width:100%", css)
        self.assertIn("overflow-wrap:anywhere", css)
        self.assertNotIn("overflow-x:auto", css)

    def test_feed_inserts_anchor_to_story_rank_not_card_index(self) -> None:
        interleave = _extract_js_function(self.html, "interleaveFeedCards")
        script = f"""
          {interleave}
          const full = interleaveFeedCards(
            ['story-1', 'story-2', 'story-3', 'story-4', 'story-5', 'story-6'],
            [
              {{ after: 3, html: 'onboarding' }},
              {{ after: 4, html: 'companion' }},
              {{ after: 6, html: 'editor-desk' }},
            ],
          );
          const short = interleaveFeedCards(
            ['story-1', 'story-2'],
            [{{ after: 4, html: 'companion' }}],
          );
          console.log(JSON.stringify({{ full, short }}));
        """
        self.assertEqual(
            _run_node(script),
            '{"full":["story-1","story-2","story-3","onboarding","story-4","companion","story-5","story-6","editor-desk"],"short":["story-1","story-2","companion"]}',
        )

    def test_shortcuts_dialog_and_keyboard_navigation(self) -> None:
        self.assertIn('id="shortcutsToggle"', self.html)
        self.assertIn('id="shortcutsDialog"', self.html)
        self.assertIn('id="shortcutsClose"', self.html)
        self.assertIn("function initShortcutsDialog()", self.html)
        self.assertIn("function initKeyboardNavigation()", self.html)
        self.assertIn("function selectCard(card", self.html)
        self.assertIn("function moveCardSelection(delta)", self.html)
        self.assertIn("#list > article.card-selected", self.html)
        self.assertIn("restoreCardSelection()", self.html)

    def test_search_scope_transparency_and_recovery_actions(self) -> None:
        self.assertIn('data-search-action="all"', self.html)
        self.assertIn('data-search-action="30d"', self.html)
        self.assertIn('data-search-action="clear"', self.html)
        self.assertIn("data-search-action", self.html)
        self.assertIn("empty-search-actions", self.html)

    def test_saved_view_markdown_copy_and_undo(self) -> None:
        self.assertIn('data-copy-saved="1"', self.html)
        self.assertIn("function buildSavedMarkdown(items)", self.html)
        self.assertIn("function copySavedMarkdown()", self.html)
        self.assertIn("Story removed from saved", self.html)

    def test_swipe_edge_guard_avoids_browser_gesture_conflict(self) -> None:
        self.assertIn("touchX < 24 || touchX > window.innerWidth - 24", self.html)


if __name__ == "__main__":
    unittest.main()
