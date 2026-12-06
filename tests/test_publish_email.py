from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from publish import email_design as design
from publish import publish_email as email
from tests.test_skill_lab_contract import published_record


class DailyEmailRenderingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = {
            "provider": "resend",
            "site_base": "https://www.llm-digest.com",
            "utm_source": "email",
        }
        self.recap = {
            "date": "2026-06-24",
            "intro": ["A concise lead."],
            "highlights": ["One useful thing happened."],
            "categories": [
                {
                    "name": "Hardening agents",
                    "summary": "Identity and isolation work moved forward.",
                    "articles": [
                        {
                            "title": "Agent identity access model",
                            "summary": "Agents get a governed identity.",
                            "source": "claude_blog",
                            "url": "https://example.com/agent-identity",
                        },
                        {
                            "title": "Hardware-isolated agent harness",
                            "summary": "Run agents as untrusted code.",
                            "source": "hackernews_ai",
                            "url": "https://example.com/harness",
                        },
                    ],
                },
                {
                    "name": "Coding-agent toolchain",
                    "summary": "Builder tooling keeps filling in.",
                    "articles": [
                        {
                            "title": "Declare agent config once",
                            "summary": "Sync one config across providers.",
                            "source": "hackernews_ai",
                            "url": "https://example.com/config",
                        }
                    ],
                },
            ],
        }

    def test_daily_email_has_visible_category_headers(self) -> None:
        _, document = email.render_daily(self.cfg, self.recap, [])
        body = document[document.index("<body"):]

        self.assertIn("Theme 1 of 2 · 2 items", body)
        self.assertIn("Hardening agents", body)
        self.assertIn("Identity and isolation work moved forward.", body)
        self.assertLess(body.index("Hardening agents"), body.index("Agent identity access model"))
        self.assertIn("Theme 2 of 2 · 1 item", body)
        self.assertLess(body.index("Coding-agent toolchain"), body.index("Declare agent config once"))

    def test_lead_stories_carry_their_brief_in_the_edition_language(self) -> None:
        import tempfile
        from pathlib import Path

        import brief_archive

        url = "https://example.com/agent-identity"
        cfg = dict(self.cfg, daily={"full_items_per_theme": 2})  # both stories show their text
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            brief_archive.record(root, "ru", {url: {
                "brief": "Подробный пересказ статьи.", "brief_source": "s", "written_at": "t"}})
            brief_archive.record(root, "en", {url: {
                "brief": "A detailed retelling of the article.", "brief_source": "s", "written_at": "t"}})
            with mock.patch.object(email, "ROOT", root):
                _, ru = email.render_daily(cfg, self.recap, [], locale="ru")
                _, en = email.render_daily(cfg, self.recap, [])

        self.assertIn("Подробный пересказ статьи.", ru)
        self.assertNotIn("Agents get a governed identity.", ru)
        self.assertNotIn("A detailed retelling of the article.", ru)
        self.assertIn("Run agents as untrusted code.", ru, "stories without a brief keep their summary")
        self.assertIn("A detailed retelling of the article.", en)
        self.assertNotIn("Agents get a governed identity.", en)
        self.assertIn("Run agents as untrusted code.", en, "stories without a brief keep their summary")

    def test_daily_email_text_alternative_keeps_category_headers(self) -> None:
        _, body = email.render_daily(self.cfg, self.recap, [])
        text = design.html_to_text(body)

        self.assertIn("Theme 1 of 2 · 2 items", text)
        self.assertIn("Hardening agents", text)
        self.assertLess(text.index("Hardening agents"), text.index("Agent identity access model"))
        self.assertIn("Theme 2 of 2 · 1 item", text)
        self.assertLess(text.index("Coding-agent toolchain"), text.index("Declare agent config once"))

    def test_daily_email_does_not_add_skill_lab_promotion(self) -> None:
        _, body = email.render_daily(self.cfg, self.recap, [])
        self.assertNotIn("Agent Skill Lab", body)

    def test_a_card_without_a_story_page_links_to_its_source(self) -> None:
        stored = email.story_sid("https://example.com/agent-identity")
        with mock.patch.object(email.story_store, "load_index", return_value={stored: {}}):
            _, body = email.render_daily(self.cfg, self.recap, [])

        self.assertIn(f'href="https://www.llm-digest.com/story/{stored}?utm_source=email&amp;utm_content=story&amp;', body)
        self.assertIn('href="https://example.com/harness"', body)
        self.assertNotIn(f'/story/{email.story_sid("https://example.com/harness")}', body)

    def test_footer_links_stay_in_the_edition_language(self) -> None:
        _, body = email.render_daily(self.cfg, self.recap, [], locale="ko")

        footer = body[body.index("/ko/daily/2026-06-24?"):]
        self.assertIn('href="https://www.llm-digest.com/ko/weekly?', footer)
        self.assertNotIn('href="https://www.llm-digest.com/weekly?', footer)

    def test_a_card_from_a_news_search_names_the_publisher_not_the_search(self) -> None:
        recap = json.loads(json.dumps(self.recap))
        recap["categories"][0]["articles"][0].update(source="hackernews_ai", publisher_name="BigGo Finance")
        _, body = email.render_daily(self.cfg, recap, [])
        card = body[body.index("Agent identity access model"):body.index("Hardware-isolated agent harness")]
        self.assertIn("BigGo Finance", card)
        self.assertNotIn("Hacker News AI", card)

    def test_the_text_part_does_not_print_the_forward_link(self) -> None:
        _, body = email.render_daily(self.cfg, self.recap, [])
        text = design.html_to_text(body)
        self.assertIn("Forward it", text)
        self.assertNotIn("mailto:", text)


class WeeklyEmailStoryLinkTest(unittest.TestCase):
    def test_a_card_without_a_story_page_links_to_its_source(self) -> None:
        cfg = {
            "provider": "resend",
            "site_base": "https://www.llm-digest.com",
            "utm_source": "email",
            "weekly": {"articles_per_category": 3, "max_favorites": 0},
        }
        week = {
            "week": "2026-W36",
            "start": "2026-09-05",
            "end": "2026-09-11",
            "title": "What happened in AI this week",
            "highlights": ["One useful thing happened."],
            "categories": [{"name": "Agents", "articles": [
                {"title": "Stored", "source": "claude_blog", "url": "https://example.com/stored"},
                {"title": "From the pool", "source": "claude_blog", "url": "https://example.com/pool-only"},
            ]}],
        }
        stored = email.story_sid("https://example.com/stored")
        with mock.patch.object(email.story_store, "load_index", return_value={stored: {}}):
            _, body = email.render_weekly(cfg, week, [], [])

        self.assertIn(f'href="https://www.llm-digest.com/story/{stored}?utm_source=email&amp;utm_content=story&amp;', body)
        self.assertIn('href="https://example.com/pool-only"', body)
        self.assertNotIn(f'/story/{email.story_sid("https://example.com/pool-only")}', body)

    def weekly(self, locale: str = "en", **week) -> tuple[str, str]:
        cfg = {
            "provider": "resend",
            "site_base": "https://www.llm-digest.com",
            "utm_source": "email",
            "weekly": {"articles_per_category": 3, "max_favorites": 0},
        }
        base = {
            "week": "2026-W36", "start": "2026-09-05", "end": "2026-09-11",
            "title": "What happened in AI this week", "highlights": ["One useful thing happened."], "categories": [],
        }
        return email.render_weekly(cfg, {**base, **week}, [], [], locale=locale)

    def test_the_weekly_forward_message_says_this_week_in_every_language(self) -> None:
        from urllib.parse import unquote

        for locale in email.LOCALES:
            with self.subTest(locale=locale):
                _, body = self.weekly(locale)
                forward = unquote(body[body.index("mailto:?subject="):].split('"')[0])
                daily = email._t(locale, "share_body", url="U", sub="S").split("U")[0]
                weekly = email._t(locale, "share_body_weekly", url="U", sub="S").split("U")[0]
                self.assertNotEqual(daily, weekly)
                self.assertIn(weekly, forward)
                self.assertNotIn(daily, forward)

    def test_a_subject_drops_the_full_stop_of_any_script_before_the_separator(self) -> None:
        subject, _ = self.weekly("zh-tw", highlights=["模型權重已公開。"])
        self.assertNotIn("。", subject)


class WeeklySkillLabEmailTest(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = {
            "provider": "resend",
            "site_base": "https://www.llm-digest.com",
            "utm_source": "email",
            "weekly": {"articles_per_category": 3, "max_favorites": 0},
        }
        self.week = {
            "week": "2026-W36",
            "start": "2026-09-05",
            "end": "2026-09-11",
            "title": "What happened in AI this week",
            "intro": ["A concise week."],
            "highlights": ["One useful thing happened."],
            "categories": [],
        }
        self.lab = json.loads(
            (email.ROOT / "data/playbook/lab/protocol.json").read_text(encoding="utf-8")
        )
        self.lab["summary"] = "Nine runs per result, with the failed runs included."

    def write_lab_store(self, directory: Path, records: list[dict]) -> None:
        summaries = []
        for record in records:
            source = json.dumps(record, sort_keys=True).encode()
            (directory / f"{record['slug']}.json").write_bytes(source)
            summary = {
                field: record[field]
                for field in (
                    "id", "slug", "pilot_edition", "pilot_size", "state", "date",
                    "generated_at", "featured_until", "title", "question", "summary",
                )
            }
            summary.update({
                "schema_version": 1,
                "url": f"/playbook/lab/{record['slug']}",
                "content_sha256": hashlib.sha256(source).hexdigest(),
            })
            summaries.append(summary)
        summaries.sort(
            key=lambda row: (row["pilot_edition"], row["date"]),
            reverse=True,
        )
        (directory / "index.json").write_text(json.dumps(summaries), encoding="utf-8")
        if records:
            latest = max(
                records,
                key=lambda row: (row["pilot_edition"], row["date"]),
            )
            (directory / "latest.json").write_text(json.dumps(latest), encoding="utf-8")

    def test_weekly_email_includes_current_lab_with_attributed_durable_link(self) -> None:
        _, body = email.render_weekly(self.cfg, self.week, [], [], self.lab)

        self.assertIn("Agent Skill Lab · Pilot 0/3", body)
        self.assertIn("Agent skills need receipts", body)
        self.assertIn("Nine runs per result", body)
        self.assertIn("/playbook/lab/protocol?utm_source=email", body)
        self.assertIn("utm_campaign=skill_lab_0", body)
        self.assertIn("ref=weekly_email", body)

    def test_weekly_email_links_the_video_anchor_only_when_present(self) -> None:
        with_video = {**self.week, "video": {"youtube_id": "KNEGLmDOnLc"}}
        _, body = email.render_weekly(self.cfg, with_video, [], [], None)
        tagged = email.tag_reader_links(self.cfg, body)
        links = [h for h in __import__("re").findall(r'href="([^"]+)"', tagged) if h.endswith("#video")]
        self.assertEqual(len(links), 1)
        self.assertIn(f"/weekly/{self.week['week']}?utm_source=email", links[0])
        self.assertIn("rid={{{contact.reader_id|none}}}", links[0])
        self.assertIn("Watch the weekly explainer", body)
        _, plain = email.render_weekly(self.cfg, self.week, [], [], None)
        self.assertNotIn("#video", plain)

    def test_weekly_email_without_current_lab_is_unchanged(self) -> None:
        _, body = email.render_weekly(self.cfg, self.week, [], [], None)
        self.assertNotIn("Agent Skill Lab", body)

    def test_skill_lab_selector_carries_an_unsent_record_into_the_next_week(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.write_lab_store(directory, [self.lab])

            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                selected = email.skill_lab_in_window("2026-09-05", "2026-09-11")
                already_sent = email.skill_lab_in_window(
                    "2026-09-05", "2026-09-11", {"lab-protocol"}
                )

            self.assertEqual(selected["id"], "lab-protocol")
            self.assertIsNone(already_sent)

    def test_skill_lab_selector_honors_feature_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            expired = {**self.lab, "featured_until": "2026-09-04"}
            self.write_lab_store(directory, [expired])

            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                selected = email.skill_lab_in_window("2026-09-05", "2026-09-11")

            self.assertIsNone(selected)

    def test_skill_lab_selector_rejects_a_valid_result_in_an_invalid_store_sequence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            result = published_record(3, "context-skill")
            self.write_lab_store(directory, [result])

            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                selected = email.skill_lab_in_window("2026-09-13", "2026-09-19")

            self.assertIsNone(selected)

    def test_malformed_or_stale_lab_data_fails_soft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            self.write_lab_store(directory, [self.lab])
            index_path = directory / "index.json"
            malformed = json.loads(index_path.read_text())
            malformed[0]["pilot_edition"] = "corrupt"
            index_path.write_text(json.dumps(malformed), encoding="utf-8")

            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                self.assertIsNone(email.skill_lab_in_window("2026-09-05", "2026-09-11"))

            self.write_lab_store(directory, [self.lab])
            changed = {**self.lab, "summary": "Changed after indexing."}
            (directory / "protocol.json").write_text(json.dumps(changed), encoding="utf-8")
            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                self.assertIsNone(email.skill_lab_in_window("2026-09-05", "2026-09-11"))

            invalid = {**self.lab}
            invalid.pop("method")
            self.write_lab_store(directory, [invalid])
            with mock.patch.object(email, "SKILL_LAB_DIR", directory):
                self.assertIsNone(email.skill_lab_in_window("2026-09-05", "2026-09-11"))

    def test_successful_weekly_send_records_the_lab_id_without_losing_week_state(self) -> None:
        state = {
            "weekly": {
                "last_sent_week": "2026-W35",
                "sent_skill_lab_ids": ["lab-older"],
                "future_field": "preserve",
            }
        }

        email.advance_weekly_state(state, "2026-W36", "lab-protocol")

        self.assertEqual(state["weekly"]["last_sent_week"], "2026-W36")
        self.assertEqual(
            state["weekly"]["sent_skill_lab_ids"], ["lab-older", "lab-protocol"]
        )
        self.assertEqual(state["weekly"]["future_field"], "preserve")


if __name__ == "__main__":
    unittest.main()


class ReaderIdLinkTest(unittest.TestCase):
    cfg = {"provider": "resend", "site_base": "https://www.llm-digest.com", "utm_source": "email"}

    def test_tags_every_tracked_site_link_once(self) -> None:
        body = (
            '<a href="https://www.llm-digest.com/story/abc?utm_source=email">s</a>'
            '<a href="https://www.llm-digest.com/?item=x&amp;fb=useful&amp;utm_source=email">f</a>'
            '<a href="{{{RESEND_UNSUBSCRIBE_URL}}}">u</a>'
            '<a href="https://example.com/original?utm_source=email">o</a>'
            '<img src="https://www.llm-digest.com/logo.png">'
        )
        tagged = email.tag_reader_links(self.cfg, body)
        token = "&amp;rid={{{contact.reader_id|none}}}"
        self.assertIn(f'/story/abc?utm_source=email{token}"', tagged)
        self.assertIn(f'fb=useful&amp;utm_source=email{token}"', tagged)
        self.assertIn('href="{{{RESEND_UNSUBSCRIBE_URL}}}"', tagged)
        self.assertIn('href="https://example.com/original?utm_source=email"', tagged)
        self.assertEqual(tagged.count("rid="), 2)
        self.assertEqual(email.tag_reader_links(self.cfg, tagged), tagged)

    def test_rendered_daily_links_all_carry_the_token_in_html_and_text(self) -> None:
        recap = {
            "date": "2026-06-24",
            "intro": ["Lead."],
            "categories": [{"name": "C", "articles": [
                {"title": "T", "summary": "S", "source": "claude_blog", "url": "https://example.com/a"},
            ]}],
        }
        _subject, body = email.render_daily(self.cfg, recap, [])
        tagged = email.tag_reader_links(self.cfg, body)
        site_links = [h for h in __import__("re").findall(r'href="([^"]+)"', tagged) if h.startswith("https://www.llm-digest.com/")]
        self.assertTrue(site_links)
        for href in site_links:
            self.assertIn("rid={{{contact.reader_id|none}}}", href)
        self.assertIn("&rid={{{contact.reader_id|none}}}", design.html_to_text(tagged))

    def test_video_link_targets_the_video_anchor_and_keeps_the_token(self) -> None:
        base = {"date": "2026-06-24", "intro": ["Lead."], "categories": [{"name": "C", "articles": [
            {"title": "T", "summary": "S", "source": "claude_blog", "url": "https://example.com/a"}]}]}
        recap = {**base, "video": {"youtube_id": "KNEGLmDOnLc"}}
        _subject, body = email.render_daily(self.cfg, recap, [])
        tagged = email.tag_reader_links(self.cfg, body)
        self.assertIn("Watch the 2-minute explainer", tagged)
        link = [h for h in __import__("re").findall(r'href="([^"]+)"', tagged) if h.endswith("#video")]
        self.assertEqual(len(link), 1, "rid must come before the #video fragment")
        self.assertEqual(len(link), 1)
        self.assertTrue(link[0].startswith("https://www.llm-digest.com/daily/2026-06-24?"))
        self.assertIn("rid={{{contact.reader_id|none}}}", link[0])

    def test_no_video_link_without_a_valid_video(self) -> None:
        base = {"date": "2026-06-24", "intro": ["Lead."], "categories": [{"name": "C", "articles": [
            {"title": "T", "summary": "S", "source": "claude_blog", "url": "https://example.com/a"}]}]}
        for video in (None, {"youtube_id": "bad"}):
            _subject, body = email.render_daily(self.cfg, {**base, "video": video}, [])
            self.assertNotIn("#video", body)

    def test_send_skips_tagging_when_the_property_cannot_be_ensured(self) -> None:
        with mock.patch.object(email.requests, "get", side_effect=RuntimeError("offline")):
            self.assertFalse(email.ensure_reader_id_property("key"))

    def test_existing_property_is_not_recreated(self) -> None:
        listed = mock.Mock(status_code=200)
        listed.json.return_value = {"data": [{"key": "reader_id"}]}
        with mock.patch.object(email.requests, "get", return_value=listed), \
                mock.patch.object(email.requests, "post") as post:
            self.assertTrue(email.ensure_reader_id_property("key"))
        post.assert_not_called()

    def test_missing_property_is_created_with_the_rejected_fallback(self) -> None:
        listed = mock.Mock(status_code=200)
        listed.json.return_value = {"data": []}
        with mock.patch.object(email.requests, "get", return_value=listed), \
                mock.patch.object(email.requests, "post", return_value=mock.Mock(status_code=201)) as post:
            self.assertTrue(email.ensure_reader_id_property("key"))
        self.assertEqual(
            post.call_args.kwargs["json"],
            {"key": "reader_id", "type": "string", "fallback_value": "none"},
        )
