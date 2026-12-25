"""The action line and topic link of a recap card, from the validator to every surface."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import render_static_pages as render
from publish import publish_email as email

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import deck_bundle  # noqa: E402
import recap_fields  # noqa: E402
import recap_i18n  # noqa: E402
import source_quotes  # noqa: E402
import topic_links  # noqa: E402
from publish.email_design import html_to_text  # noqa: E402

ACTION = "Pin the Acme SDK to 2.1.3 before you upgrade; 2.2 changes the default timeout."
QUOTE = "2.2.0 lowers the default timeout; users who need the old value should stay on 2.1.3."


def load_common(kind: str):
    path = ROOT / ".agents" / "skills" / f"{kind}-summary" / "scripts" / f"{kind}_common.py"
    spec = importlib.util.spec_from_file_location(f"{kind}_common_recap_fields", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


COMMON = {kind: load_common(kind) for kind in ("daily", "weekly")}


def article(n: int, **fields) -> dict:
    return {
        "title": f"Acme ships part {n}", "summary": "The release is out.", "source": "openai_blog",
        "url": f"https://example.com/{n}", "published": "2026-12-24T00:00:00Z", **fields,
    }


def recap(*articles: dict, kind: str = "daily") -> dict:
    ids = {"date": "2026-12-24"} if kind == "daily" else {"week": "2026-W52", "start": "2026-12-19", "end": "2026-12-25"}
    return {
        **ids, "title": "T", "intro": ["I."], "highlights": ["H."], "article_count": len(articles),
        "generated_at": "2026-12-24T23:00:00Z",
        "categories": [{"name": "N", "slug": "n", "summary": "S.", "articles": list(articles)}],
    }


class ValidationTest(unittest.TestCase):
    def errors(self, *articles: dict, kind: str = "daily", topics=("mcp",)) -> str:
        return "\n".join(COMMON[kind].validate_recap(recap(*articles, kind=kind), topics))

    def test_a_recap_without_the_fields_and_one_with_them_are_valid(self) -> None:
        for kind in ("daily", "weekly"):
            with self.subTest(kind):
                self.assertEqual(self.errors(article(1), kind=kind), "")
                self.assertEqual(self.errors(article(1, do_this=ACTION, do_this_quote=QUOTE, topic="mcp"), kind=kind), "")
                self.assertEqual(self.errors(article(1, do_this="Turn on request signing for every webhook you expose."), kind=kind), "")

    def test_a_number_the_quote_lacks_is_refused(self) -> None:
        self.assertIn("2.1.3", self.errors(article(1, do_this=ACTION)))
        self.assertIn("states 2.1.3", self.errors(article(1, do_this=ACTION, do_this_quote="2.2 lowers the timeout.")))

    def test_filler_restatements_and_two_sentences_are_refused(self) -> None:
        for action, reason in (
            ("Try it.", "characters"),
            ("Check your webhooks. " + "x" * 200, "characters"),
            ("", "characters"),
            ("Rotate the webhook keys today. Then sign every request.", "one sentence"),
            ("The release Acme ships is out with part", "repeats"),
        ):
            with self.subTest(action[:30]):
                self.assertIn(reason, self.errors(article(1, do_this=action)))

    def test_an_action_that_names_no_step_is_refused(self) -> None:
        for filler in (
            "Try it on your own stack before the end of the week.",
            "Read the post and decide whether your team needs it.",
            "Consider whether this fits the way your team works.",
            "Keep an eye on this release over the next few weeks.",
            "This is an interesting result for teams that run agents.",
        ):
            with self.subTest(filler):
                self.assertIn("no concrete step", self.errors(article(1, do_this=filler)))

    def test_the_count_and_the_place_are_limited(self) -> None:
        act = {"do_this": "Turn on request signing for every webhook you expose."}
        self.assertIn("in place 4", self.errors(article(1), article(2), article(3), article(4, **act)))
        two = [{"name": "N", "slug": s, "summary": "S.", "articles": [article(i, **act) for i in range(3)]} for s in "ab"]
        for kind, limit in (("daily", 3), ("weekly", 5)):
            with self.subTest(kind):
                errors = COMMON[kind].validate_recap({**recap(kind=kind), "categories": two})
                self.assertIn(f"allows at most {limit}", "\n".join(errors))

    def test_a_field_off_the_article_or_without_its_action_is_refused(self) -> None:
        errors = COMMON["daily"].validate_recap({**recap(article(1, do_this_quote=QUOTE)), "do_this": ACTION})
        self.assertIn("belongs on an article", "\n".join(errors))
        self.assertIn("no 'do_this'", "\n".join(errors))

    def test_an_unknown_topic_is_refused_only_when_topics_are_given(self) -> None:
        self.assertIn("'nope' is not a topic", self.errors(article(1, topic="nope")))
        self.assertEqual(self.errors(article(1, topic="nope"), topics=None), "")

    def test_a_topic_that_is_not_text_is_explained(self) -> None:
        self.assertIn("must be a topic slug", self.errors(article(1, topic=["mcp"])))

    def test_the_skill_examples_pass(self) -> None:
        for kind, common in COMMON.items():
            with self.subTest(kind):
                skill = (ROOT / ".agents" / "skills" / f"{kind}-summary" / "SKILL.md").read_text(encoding="utf-8")
                example = json.loads(re.search(r"```json\n(.*?)```", skill, re.S).group(1))
                topics = {t["topic"] for t in common.topic_choices()}
                self.assertEqual(common.validate_recap(example, topics), [])
                self.assertIn("do_this", example["categories"][0]["articles"][0])

    def test_versions_are_never_rounded_and_measured_figures_are(self) -> None:
        self.assertEqual(source_quotes.missing_numbers("Move to Astra 6.1", "Astra 6.14 is out"), ["6.1"])
        self.assertEqual(source_quotes.missing_numbers("Move to 2.2", "2.2.0 is out"), [])
        self.assertEqual(source_quotes.missing_numbers("Expect 40% less", "cost fell 39.7%"), [])


class PreviouslyCoveredTest(unittest.TestCase):
    def test_a_story_of_the_last_three_recaps_is_marked(self) -> None:
        launch = {"title": "Moonshot releases Kimi K3.1 with open weights", "url": "https://a.example/kimi", "source": "openai_blog"}
        with tempfile.TemporaryDirectory() as tmp:
            for day, card in (("2026-12-19", launch), ("2026-12-23", {**launch, "title": "Kimi K3.1 released by Moonshot with open weights"}),
                              ("2026-12-21", article(1)), ("2026-12-22", article(2)), ("2026-12-24", article(3))):
                (Path(tmp) / f"{day}.json").write_text(json.dumps(recap(card)), encoding="utf-8")
            (Path(tmp) / "index.json").write_text("{}", encoding="utf-8")
            rows = [{**launch, "url": "https://b.example/kimi-k3-1"}, article(9, title="Postgres adds a queue for jobs")]
            self.assertEqual(deck_bundle.mark_previously_covered(rows, Path(tmp), "2026-12-24"), 1)
            self.assertEqual(rows[0]["previously_covered"], "2026-12-23")
            self.assertIn("Kimi K3.1", rows[0]["previous_title"])
            self.assertNotIn("previously_covered", rows[1])
            old = [{**launch, "url": "https://b.example/kimi-k3-1"}]
            (Path(tmp) / "2026-12-23.json").write_text(json.dumps(recap(article(4))), encoding="utf-8")
            self.assertEqual(deck_bundle.mark_previously_covered(old, Path(tmp), "2026-12-24"), 0, "the 19th is four recaps back")


class SurfaceTest(unittest.TestCase):
    PAGES = {"mcp": topic_links.Link("/topic/mcp", "A <standard> for tools")}
    CARDS = (article(1, do_this=ACTION, do_this_quote=QUOTE, topic="mcp"), article(2, topic="mcp"), article(3, topic="gone"))

    def test_the_page_shows_the_action_once_and_one_link_per_topic(self) -> None:
        with patch.object(render, "topic_pages", lambda locale: self.PAGES):
            for locale, label in (("en", "Do this:"), ("ko", "해볼 일:"), ("ru", "Что сделать:"), ("zh-tw", "可以這樣做：")):
                with self.subTest(locale):
                    html = render.render_categories(copy.deepcopy(recap(*self.CARDS)), "daily-link", locale=locale)
                    self.assertIn(f"<strong>{label}</strong> {ACTION}", html)
                    self.assertEqual(html.count('class="art-topic"'), 1)
                    self.assertIn('href="/topic/mcp" data-track="recap-topic">A &lt;standard&gt; for tools</a>', html)
                    self.assertNotIn("gone", html)
                    self.assertNotIn(QUOTE, html)

    def test_a_story_with_an_action_shows_no_playbook_takeaway(self) -> None:
        cards = [article(1, do_this=ACTION, do_this_quote=QUOTE), article(2)]
        playbook = {render.story_sid(c["url"]): {
            "id": "c", "kind": "source-backed", "title": "Card", "problem": "P.", "apply": "Do the card.", "result": "R.",
            "source_url": c["url"], "source_sid": render.story_sid(c["url"]), "edition": "2026-12-24",
            "evidence": {"kind": "source-measured", "note": "N."},
        } for c in cards}
        html = render.render_categories(recap(*cards), "daily-link", playbook_index=playbook, playbook_cap=3)
        self.assertEqual(html.count("Do the card."), 1)

    def test_both_emails_show_the_action_the_topic_and_every_summary(self) -> None:
        cfg = email.load_config()
        with patch.object(email.topic_links, "topic_pages", lambda *a: self.PAGES):
            for kind, render_email in (("daily", email.render_daily), ("weekly", email.render_weekly)):
                source = recap(*self.CARDS, kind=kind)
                _, body = render_email(cfg, source, [], *([[]] if kind == "weekly" else []))
                text = html_to_text(body)
                with self.subTest(kind):
                    self.assertIn(f"Do this:</strong> {ACTION}", body)
                    self.assertIn(f"Do this: {ACTION}", " ".join(text.split()))
                    self.assertRegex(text, r"Topic:\s+A <standard> for tools")
                    self.assertEqual(body.count("utm_content=topic"), 1)
                    self.assertEqual(body.count("The release is out."), 3)
                    self.assertNotIn("/community/", body)

    def test_a_topic_page_missing_in_a_language_links_the_english_one(self) -> None:
        pages = topic_links.topic_pages(ROOT / "data", ROOT / "web", "ko")
        self.assertEqual(set(pages), {t["topic"] for t in topic_links.topic_choices(ROOT / "data")})
        with tempfile.TemporaryDirectory() as tmp:
            english = topic_links.topic_pages(ROOT / "data", Path(tmp), "ko")
        self.assertTrue(all(link.href.startswith("/topic/") for link in english.values()), english)


class TranslationTest(unittest.TestCase):
    def test_the_action_is_translated_where_the_english_has_one(self) -> None:
        source = recap(article(1, do_this=ACTION, do_this_quote=QUOTE, topic="mcp"), article(2))
        cards = recap_i18n.skeleton(source)["categories"][0]["articles"]
        self.assertEqual(cards[0]["do_this"], ACTION)
        self.assertNotIn("do_this_quote", cards[0])
        self.assertNotIn("do_this", cards[1])
        ko = {
            "title": "12월 24일 AI 데일리: 에크미 출시", "description": "에크미가 새 버전을 냈다.", "intro": ["요약이다."], "highlights": ["출시했다."],
            "categories": [{"name": "출시", "summary": "나왔다.", "articles": [
                {"url": c["url"], "title": "에크미 출시", "summary": "새 버전이 나왔다."} for c in cards]}],
        }
        errors = "\n".join(recap_i18n.validate(ko, source, "ko"))
        self.assertIn("articles[0].do_this", errors)
        ko["categories"][0]["articles"][0]["do_this"] = "업그레이드 전에 SDK를 2.1.3으로 고정하기. 2.2는 기본 제한 시간을 30초로 줄인다"
        self.assertEqual(recap_i18n.validate(ko, source, "ko"), [])
        ko["categories"][0]["articles"][0]["do_this"] = "업그레이드 전에 SDK를 2.0.9로 고정하기"
        self.assertIn("keep 2.1.3", "\n".join(recap_i18n.validate(ko, source, "ko")))
        ko["categories"][0]["articles"][0]["do_this"] = "업그레이드 전에 SDK를 2.1.3으로 고정하기. 2.2는 기본 제한 시간을 30초로 줄인다"
        ko["categories"][0]["articles"][1]["do_this"] = "없는 할 일을 만들기"
        self.assertIn("the English article has none", "\n".join(recap_i18n.validate(ko, source, "ko")))

    def test_a_recap_its_own_validator_refuses_is_not_translated(self) -> None:
        report = "[invalid] 2026-12-24.json:\n  - no quote\n  - no topic\n[invalid] 2026-12-23.json:\n  - other\n"
        for ident, expected in (("2026-12-24", ["no quote", "no topic"]), ("2026-12-22", [])):
            with patch.object(recap_i18n.subprocess, "run") as run:
                run.return_value.stderr = report
                self.assertEqual(recap_i18n.source_errors("daily", ident), expected)


if __name__ == "__main__":
    unittest.main()
