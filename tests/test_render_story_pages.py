from __future__ import annotations

import unittest

from pipeline import render_static_pages as render
from source_labels import source_name


class StoryPageRenderingTest(unittest.TestCase):
    def test_story_body_prefers_brief_over_flattened_rss_body(self) -> None:
        rec = {
            "sid": "c9ab8f8aa14fe295",
            "title": "Claude Fable is relentlessly proactive",
            "url": "https://example.com/story",
            "summary": "Raw article paragraph. " * 100,
            "summary_1line": "A concise account of an agent autonomously debugging a browser issue.",
            "why_it_matters": "Matches feed focus: agent, claude code.",
            "image_url": "https://example.com/screenshot.jpg",
            "matched_topics": ["agent", "claude code"],
            "published": "2026-06-11T23:35:17+00:00",
        }

        body = render.render_story_body(rec, render.StoryIndex.build({rec["sid"]: rec}))

        self.assertIn("In brief", body)
        self.assertIn("A concise account of an agent", body)
        self.assertNotIn("Raw article paragraph", body)
        self.assertNotIn("Why it matters", body)
        self.assertNotIn("Matches feed focus", body)
        self.assertIn('class="story-lead"', body)
        self.assertIn('class="story-img"', body)
        self.assertIn('class="story-topics"', body)
        self.assertIn('class="story-source-gate"', body)

    def test_story_page_status_line_names_the_source(self) -> None:
        import tempfile
        from pathlib import Path
        from unittest import mock

        rec = {
            "sid": "0001057cafdd5edc",
            "title": "Introducing ChatGPT Futures",
            "url": "https://openai.com/index/introducing-chatgpt-futures",
            "source": "openai_blog",
            "type": "news",
            "summary_1line": "Meet the class.",
            "published": "2026-05-06T10:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render, "WEB_DIR", Path(tmp)):
            render.render_story_pages("https://www.llm-digest.com", {rec["sid"]: rec}, {})
            html = (Path(tmp) / "story" / f"{rec['sid']}.html").read_text(encoding="utf-8")
        self.assertIn('<p id="meta" class="muted">OpenAI Blog · May 6, 2026 · news</p>', html)

    def test_story_member_uses_source_brief_context_hierarchy(self) -> None:
        rec = {
            "sid": "aaaaaaaaaaaaaaaa",
            "title": "Access returns under changed terms",
            "url": "https://example.com/access",
            "source": "example",
            "summary_1line": "The model returned with a new data-sharing requirement.",
            "why_it_matters": "Teams must review retention terms before restoring traffic.",
            "published": "2026-06-20T10:00:00+00:00",
        }

        body = render.render_story_body(
            rec,
            render.StoryIndex.build({rec["sid"]: rec}, {rec["sid"]: ("claude-fable", "Claude Fable")}),
        )

        self.assertLess(body.index("In brief"), body.index("Why it matters"))
        self.assertIn("Continues in", body)
        self.assertIn("open the evidence trace", body)
        self.assertIn("Continue reading", body)
        self.assertIn("Read the original", body)

    def test_story_page_css_uses_source_dossier_system(self) -> None:
        css = render.STORY_PAGE_CSS

        self.assertIn(".story-hero", css)
        self.assertIn(".story-context-grid", css)
        self.assertIn(".story-source-gate", css)
        self.assertIn("@media (prefers-reduced-motion:reduce)", css)

    def test_story_page_suppresses_generic_source_logo_images(self) -> None:
        rec = {
            "sid": "aaaaaaaaaaaaaaaa",
            "title": "A useful platform update",
            "url": "https://example.com/update",
            "summary_1line": "A concise platform update.",
            "image_url": "https://example.com/assets/logo/logo_bigger.jpg",
            "published": "2026-06-20T10:00:00+00:00",
        }

        body = render.render_story_body(rec, render.StoryIndex.build({rec["sid"]: rec}))

        self.assertNotIn('class="story-img"', body)

    def test_story_brief_caps_raw_summary_fallback(self) -> None:
        rec = {
            "title": "A useful story",
            "summary": "word " * 200,
            "summary_1line": "",
        }

        brief = render.story_brief(rec)

        self.assertLessEqual(len(brief), render.STORY_BRIEF_MAX_CHARS)
        self.assertTrue(brief.endswith("…"))

    def _body(self, rec: dict, others: list[dict], storyline_of: dict | None = None) -> str:
        stories = {item["sid"]: item for item in (rec, *others)}
        return render.render_story_body(rec, render.StoryIndex.build(stories, storyline_of))

    def _story(self, sid: str, title: str, day: int, **fields) -> dict:
        return {
            "sid": sid * 16,
            "title": title,
            "url": f"https://example.com/{sid}",
            "source": "example",
            "type": "news",
            "published": f"2026-06-{day:02d}T12:00:00+00:00",
            **fields,
        }

    def test_a_shared_title_word_links_nothing(self) -> None:
        current = self._story("a", "Claude Fable is relentlessly proactive", 11, matched_topics=["agent"])
        same_word = self._story("b", "Initial impressions of Claude Fable 5", 10, matched_topics=["agent"])

        body = self._body(current, [same_word])

        self.assertNotIn("Earlier", body)
        self.assertNotIn(same_word["title"], body)

    def test_a_storyline_member_shows_only_earlier_members_of_its_thread(self) -> None:
        current = self._story("a", "Claude Fable is relentlessly proactive", 11)
        same_word = self._story("b", "Initial impressions of Claude Fable 5", 10)
        member = self._story("c", "Access changes after the model launch", 9, source="search_cn_open_weight_labs")
        later = self._story("d", "Access returns", 12)
        thread = {item["sid"]: ("claude-fable", "Claude Fable") for item in (current, member, later)}

        body = self._body(current, [same_word, member, later], thread)

        self.assertIn("Earlier in this storyline", body)
        self.assertIn(member["title"], body)
        self.assertNotIn(same_word["title"], body)
        self.assertNotIn(later["title"], body)
        self.assertNotIn("search_cn_open_weight_labs", body)
        self.assertIn(source_name("search_cn_open_weight_labs"), body)

    def test_a_release_shows_earlier_releases_of_the_same_repository(self) -> None:
        def release(sid: str, day: int, repo: str) -> dict:
            url = f"https://github.com/{repo}/releases/tag/v{day}"
            return self._story(sid, f"{repo} v{day}", day, type="release", url=url, source="simon_willison")

        current = release("a", 11, "openai/codex")

        body = self._body(current, [release("b", 10, "openai/codex"), release("c", 9, "simonw/llm"), release("d", 12, "openai/codex")])

        self.assertIn("Earlier releases of this project", body)
        self.assertIn("openai/codex v10", body)
        self.assertNotIn("simonw/llm", body)
        self.assertNotIn("openai/codex v12", body)

    def test_a_story_page_does_not_link_to_the_feed_for_a_story_it_no_longer_holds(self) -> None:
        body = self._body(self._story("a", "A story", 11), [])

        self.assertNotIn("/?item=", body)

    def test_storyline_body_prioritizes_latest_change_and_builder_action(self) -> None:
        storyline = {
            "slug": "claude-fable",
            "label": "Claude Fable",
            "editorial": {
                "status": {
                    "state": "Available with data sharing",
                    "tone": "now",
                    "changed": "2026-06-20",
                    "detail": "Access returned under changed data terms.",
                },
                "whats_new": "Access returned on Bedrock with data sharing required.",
                "tldr": "The model launched, was suspended, and later returned.",
                "take_for_builders": "Review retention terms before restoring traffic.",
                "beats": [
                    {
                        "kicker": "NOW",
                        "tone": "now",
                        "headline": "Access returns with changed terms",
                        "sids": ["aaaaaaaaaaaaaaaa"],
                    }
                ],
                "open_questions": ["Will private inference return?"],
            },
            "days": [
                {
                    "date": "2026-06-20",
                    "items": [
                        {
                            "sid": "aaaaaaaaaaaaaaaa",
                            "title": "Access returns",
                            "url": "https://example.com/access",
                            "published": "2026-06-20T10:00:00+00:00",
                            "source": "example",
                        }
                    ],
                }
            ],
        }

        body = render.render_storyline_body(storyline, set())

        self.assertLess(body.index("Latest change"), body.index("The story so far"))
        self.assertLess(body.index("Builder action"), body.index("Evidence trace"))
        self.assertIn('role="tablist"', body)
        self.assertIn('role="tabpanel"', body)
        self.assertIn("<details class=\"sl-background\">", body)
        self.assertIn('class="sl-latest-head"', body)
        self.assertIn('class="sl-background-label">Earlier context', body)
        self.assertIn('class="sl-background-title">The story so far', body)
        self.assertIn("<details class=\"sl-agents\">", body)
        self.assertEqual(body.count("Review retention terms before restoring traffic."), 1)
        self.assertNotIn("Access returned under changed data terms.", body)

    def test_storyline_access_track_explains_every_phase_on_small_screens(self) -> None:
        status = {
            "track": [
                {"label": "available", "detail": "Jun 9–13", "tone": "launch", "weight": 40},
                {"label": "suspended", "detail": "Jun 13–20", "tone": "alert", "weight": 38},
                {"label": "returned", "detail": "Jun 20 → now", "tone": "now", "weight": 22},
            ]
        }

        html = render._sl_access_track(status)

        self.assertIn("sl-track-legend", html)
        self.assertIn("available", html)
        self.assertIn("suspended", html)
        self.assertIn("returned", html)

    def test_uncovered_storyline_item_is_inserted_chronologically(self) -> None:
        rendered = [
            (
                {"kicker": "LAUNCH", "tone": "launch", "headline": "Launch"},
                [{"sid": "launch", "published": "2026-06-10T00:00:00+00:00"}],
            ),
            (
                {"kicker": "NOW", "tone": "now", "headline": "Now"},
                [{"sid": "now", "published": "2026-06-20T00:00:00+00:00"}],
            ),
        ]
        leftover = [
            {
                "sid": "early",
                "title": "Initial impressions",
                "published": "2026-06-09T00:00:00+00:00",
            }
        ]

        rows = render._sl_insert_uncovered(rendered, leftover)

        self.assertEqual([beat["kicker"] for beat, _ in rows], ["Context", "LAUNCH", "NOW"])
        self.assertEqual(rows[0][0]["headline"], "Initial impressions")

    def test_storyline_css_resets_framework_tab_and_details_defaults(self) -> None:
        css = render.STORYLINE_ARC_CSS

        self.assertIn('.sl-tabs[role="tablist"]', css)
        self.assertIn('background:transparent', css)
        self.assertIn('[role="tabpanel"][data-sl-view] { padding:0', css)
        self.assertIn('.sl-beat > summary { display:block', css)
        self.assertIn('.sl-beat { position:relative; margin:0 0 1.75rem; padding:0; border:0', css)
        self.assertIn('.sl-background > summary:hover', css)
        self.assertIn('.sl-beat > summary:hover', css)
        self.assertIn('.sl-delta-grid { display:grid', css)
        self.assertIn('.sl-latest { margin:0; padding:1.6rem', css)
        self.assertIn('@media (prefers-reduced-motion:reduce)', css)


if __name__ == "__main__":
    unittest.main()
