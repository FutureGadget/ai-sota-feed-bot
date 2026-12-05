"""Email readability: one theme, contrast, type scale, per-language rules,
feedback targets, sentence-boundary briefs, reading time, robust markup."""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))

import publish.publish_email as email  # noqa: E402
import publish.publish_follows as follows  # noqa: E402

DAILY_ID = "2026-12-01"
WEEKLY_ID = "2026-W49"
HEX = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐✅]")
PREHEADER = re.compile(r'<div style="display:none.*?</div>', re.S)


def contrast(a: str, b: str) -> float:
    def lum(hex_: str) -> float:
        def channel(v: int) -> float:
            v /= 255
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

        r, g, b = (int(hex_[i:i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def editions() -> list[tuple[str, str, str]]:
    """(name, locale, html) for the daily and weekly edition in every language."""
    cfg = email.load_config()
    day = json.loads((ROOT / "data" / "daily" / f"{DAILY_ID}.json").read_text(encoding="utf-8"))
    week = json.loads((ROOT / "data" / "weekly" / f"{WEEKLY_ID}.json").read_text(encoding="utf-8"))
    out = []
    for locale in email.LOCALES:
        source, used = email.localized_or_english("daily", day, DAILY_ID, locale)
        assert used == locale, f"{locale} daily translation is missing"
        out.append((f"daily-{locale}", locale, email.render_daily(cfg, source, [], used)[1]))
        source, used = email.localized_or_english("weekly", week, WEEKLY_ID, locale)
        assert used == locale, f"{locale} weekly translation is missing"
        out.append((f"weekly-{locale}", locale, email.render_weekly(cfg, source, [], [], None, used)[1]))
    return out


def follow_alert() -> str:
    cfg = {"site_base": "https://www.llm-digest.com", "utm_source": "email"}
    threads = [{"slug": "gpt-6", "label": "GPT-6", "last_updated": "2026-12-04T00:00:00+00:00", "latest_title": "GPT-6 ships"}]
    watched = [{"slug": "mcp", "label": "MCP", "items": [
        {"sid": f"s{i}", "title": f"MCP story {i}", "first_seen": "2026-12-04"} for i in range(5)
    ]}]
    return follows.render_follow_email(cfg, "key", {"id": "c-1"}, threads, watched)[1]


class EmailReadabilityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rendered = editions() + [("follow-en", "en", follow_alert())]

    def test_the_theme_table_is_the_only_source_of_colour(self):
        for path in (ROOT / "publish" / "publish_email.py", ROOT / "publish" / "publish_follows.py"):
            source = path.read_text(encoding="utf-8")
            theme = re.search(r"\nTHEME = \{\n.*?\n\}\n", source, re.S)
            outside = source.replace(theme.group(0), "") if theme else source
            self.assertEqual(HEX.findall(outside), [], path.name)
        allowed = {light for light, _ in email.THEME.values()} | {dark for _, dark in email.THEME.values()}
        for name, _, body in self.rendered:
            self.assertLessEqual({h.lower() for h in HEX.findall(body)}, allowed, name)

    def test_every_text_role_clears_4_5_to_1_on_every_surface(self):
        for scheme in (0, 1):
            for surface in ("bg", "wash"):
                for role in ("text", "body", "muted", "accent"):
                    ratio = contrast(email.THEME[role][scheme], email.THEME[surface][scheme])
                    self.assertGreaterEqual(ratio, 4.5, f"{role} on {surface} ({'dark' if scheme else 'light'})")

    def test_no_text_under_13px_and_no_uppercase_or_tracking(self):
        for name, _, body in self.rendered:
            visible = PREHEADER.sub("", body)
            sizes = {int(s) for s in re.findall(r"font-size:(\d+)px", visible)}
            self.assertGreaterEqual(min(sizes), 13, name)
            self.assertNotIn("text-transform", body, name)
            self.assertNotIn("letter-spacing", body, name)

    def test_type_scale(self):
        for name, _, body in self.rendered:
            self.assertRegex(body, r"<h1 style=\"[^\"]*font-size:(2[04])px", name)
        daily = dict((n, b) for n, _, b in self.rendered)["daily-en"]
        self.assertIn(email.styles("en")["body"], daily)
        self.assertIn("font-size:16px", email.styles("en")["body"])
        self.assertIn("font-size:14px", email.styles("en")["meta"])
        self.assertIn("font-size:18px", email.styles("en")["item"])
        self.assertIn("font-size:20px", email.styles("en")["theme"])
        self.assertIn("font-size:24px", email.styles("en")["title"])

    def test_line_height_and_wrapping_follow_the_script(self):
        for locale in email.LOCALES:
            e = email.locales.get(locale).email
            cjk = locale in ("ko", "zh-tw")
            self.assertEqual(e["lead"], 1.7 if cjk else 1.55, locale)
            self.assertEqual(e["title_lead"], 1.4 if cjk else 1.3, locale)
            self.assertIn(f"line-height:{e['lead']}", email.styles(locale)["body"])
            self.assertIn(f"line-height:{e['title_lead']}", email.styles(locale)["item"])
        bodies = {n: b for n, _, b in self.rendered}
        self.assertIn("word-break:keep-all;overflow-wrap:anywhere;line-break:strict", bodies["daily-ko"])
        self.assertIn("line-break:strict", bodies["daily-zh-tw"])
        self.assertNotIn("keep-all", bodies["daily-zh-tw"])
        self.assertNotIn("line-break", bodies["daily-ru"])

    def test_every_table_is_presentational_and_the_document_is_complete(self):
        for name, locale, body in self.rendered:
            tables = re.findall(r"<table\b[^>]*>", body)
            self.assertTrue(tables, name)
            for tag in tables:
                self.assertIn('role="presentation"', tag, name)
            self.assertRegex(body, r"<title>[^<]+</title>", name)
            self.assertIn(f'lang="{locale}"', body, name)
            self.assertIn("max-width:600px", body, name)
            self.assertIn("-webkit-text-size-adjust:100%", body, name)
            self.assertNotRegex(body, r"display:\s*(flex|grid)|var\(--|<svg|mask", name)

    def test_each_edition_stays_well_under_gmail_clipping(self):
        for name, _, body in self.rendered:
            self.assertLess(len(body.encode("utf-8")), 90_000, name)

    def test_headings_labels_and_feedback_use_words_not_emoji(self):
        for locale, copy in email.EMAIL_COPY.items():
            for key, text in copy.items():
                self.assertIsNone(EMOJI.search(text), f"{locale}.{key}: {text}")
        for name, _, body in self.rendered:
            for heading in re.findall(r"<h[12][^>]*>(.*?)</h[12]>", body, re.S):
                self.assertIsNone(EMOJI.search(heading), f"{name}: {heading}")
            for group in email.FEEDBACK_SPAN.findall(body):
                self.assertIsNone(EMOJI.search(group), name)
                self.assertEqual(len(re.findall(r"<a ", group)), 2, name)

    def test_feedback_pills_are_big_enough_to_tap(self):
        cfg = email.load_config()

        def heights(group: str) -> list[int]:
            out = []
            for style in re.findall(r'<a [^>]*style="([^"]*)"', group):
                pad = int(re.search(r"padding:(\d+)px", style).group(1))
                line = int(re.search(r"line-height:(\d+)px", style).group(1))
                self.assertIn("margin:8px 10px 0 0", style)
                out.append(line + 2 * pad + 2)
            return out

        for locale in email.LOCALES:
            large = email.feedback_links(cfg, "https://example.com/a", locale, large=True)
            small = email.feedback_links(cfg, "https://example.com/a", locale)
            self.assertEqual(min(heights(large)), 44, locale)
            self.assertGreaterEqual(min(heights(small)), 32, locale)
            self.assertIn(">" + email._t(locale, "useful") + "<", small)
            self.assertIn(">" + email._t(locale, "irrelevant") + "<", small)
            self.assertIn("fb=useful", small)
            self.assertIn("fb=irrelevant", small)

    def test_footer_links_each_get_their_own_32px_row(self):
        daily = dict((n, b) for n, _, b in self.rendered)["daily-en"]
        footer = daily[daily.rindex("border-top:1px solid"):]
        links = re.findall(r'<a href="[^"]*" style="([^"]*)"', footer)
        self.assertGreaterEqual(len(links), 3)
        for style in links:
            self.assertIn("display:block;padding:6px 0;font-size:14px;line-height:20px", style)
            self.assertIn("text-decoration:underline", style)


class SentenceClampTest(unittest.TestCase):
    def test_keeps_whole_sentences_and_never_splits_numbers(self):
        text = (
            "Qwen4 scored 7.6% higher on K3.1 tasks. The U.S. team shipped it on Dec. 4 with e.g. vLLM. "
            "A third sentence pushes the text past the limit."
        )
        self.assertEqual(
            email.sentences(text),
            ["Qwen4 scored 7.6% higher on K3.1 tasks. ", "The U.S. team shipped it on Dec. 4 with e.g. vLLM. ",
             "A third sentence pushes the text past the limit."],
        )
        clamped = email.clamp_sentences(text, 100)
        self.assertEqual(clamped, "Qwen4 scored 7.6% higher on K3.1 tasks. The U.S. team shipped it on Dec. 4 with e.g. vLLM.")
        self.assertNotIn("…", clamped)

    def test_cjk_sentences_end_at_full_width_punctuation(self):
        zh = "模型在 7.6% 的任務上領先。它支援 K3.1！真的嗎？還有更多內容在後面。"
        self.assertEqual(email.sentences(zh), ["模型在 7.6% 的任務上領先。", "它支援 K3.1！", "真的嗎？", "還有更多內容在後面。"])
        self.assertEqual(email.clamp_sentences(zh, 30), "模型在 7.6% 的任務上領先。它支援 K3.1！真的嗎？")
        ko = "에이전트가 77회 중 77회 따랐다. 도달하지 않으면 0회였다. 세 번째 문장이다."
        self.assertEqual(email.clamp_sentences(ko, 40), "에이전트가 77회 중 77회 따랐다. 도달하지 않으면 0회였다.")

    def test_a_single_long_sentence_is_cut_at_a_word_with_an_ellipsis(self):
        text = "word " * 200
        clamped = email.clamp_sentences(text, 60)
        self.assertTrue(clamped.endswith("…"))
        self.assertLessEqual(len(clamped), 60)
        self.assertEqual(email.clamp_sentences("Short. Text.", 480), "Short. Text.")

    def test_rendered_briefs_end_on_a_sentence(self):
        cfg = email.load_config()
        day = json.loads((ROOT / "data" / "daily" / f"{DAILY_ID}.json").read_text(encoding="utf-8"))
        for locale in email.LOCALES:
            source, used = email.localized_or_english("daily", day, DAILY_ID, locale)
            _, body = email.render_daily(cfg, source, [], used)
            limit = email.locales.get(locale).email["brief_chars"]
            briefs = re.findall(r'<div style="margin-top:6px;font-size:16px[^"]*"[^>]*>([^<]+)</div>', body)
            self.assertTrue(briefs, locale)
            for brief in briefs:
                text = email.html.unescape(brief)
                self.assertLessEqual(len(text), limit, f"{locale}: {text}")
                if not text.endswith("…"):
                    self.assertRegex(text, r"[.!?。！？」”\")]$", f"{locale}: {text}")


class ReadingTimeTest(unittest.TestCase):
    def test_han_text_counts_characters(self):
        self.assertEqual(email.reading_minutes("<p>" + "中" * 2000 + "</p>", "zh-tw"), 5)
        self.assertEqual(email.reading_minutes("<p>" + "中文" * 400 + " vLLM" * 230 + "</p>", "zh-tw"), 3)

    def test_the_four_languages_agree_on_one_edition(self):
        cfg = email.load_config()
        day = json.loads((ROOT / "data" / "daily" / f"{DAILY_ID}.json").read_text(encoding="utf-8"))
        minutes = []
        for locale in email.LOCALES:
            source, used = email.localized_or_english("daily", day, DAILY_ID, locale)
            subject, _ = email.render_daily(cfg, source, [], used)
            minutes.append(int(re.search(r"(\d+)", subject.rsplit("·", 1)[1]).group(1)))
        self.assertLessEqual(max(minutes) - min(minutes), 1, minutes)


class FollowAlertThemeTest(unittest.TestCase):
    def test_follow_alert_uses_the_digest_theme(self):
        body = follow_alert()
        self.assertTrue(body.startswith("<!DOCTYPE html>"))
        self.assertIn("@media (prefers-color-scheme: dark)", body)
        self.assertIn(email.styles("en")["item"], body)
        self.assertIn(email.styles("en")["body"], body)
        self.assertIn("+2 more on the live feed", body)
        self.assertIn("See what changed", follows.html_to_text(body))



class WelcomeEmailThemeTest(unittest.TestCase):
    """api/subscribe.js sends the welcome email from the Worker, so it cannot
    import the Python theme; these keep its copy equal."""

    SOURCE = (Path(__file__).resolve().parents[1] / "api" / "subscribe.js").read_text(encoding="utf-8")

    def test_welcome_palette_equals_the_digest_theme(self) -> None:
        block = re.search(r"const WELCOME_THEME = \{(.*?)\};", self.SOURCE, re.S).group(1)
        roles = {m.group(1): (m.group(2), m.group(3))
                 for m in re.finditer(r"(\w+): \['(#[0-9a-f]{6})', '(#[0-9a-f]{6})'\]", block)}
        self.assertGreaterEqual(len(roles), 6)
        for role, pair in roles.items():
            self.assertEqual(pair, email.THEME[role], f"welcome email {role} drifted from THEME")

    def test_welcome_email_takes_every_colour_from_its_theme(self) -> None:
        rest = re.sub(r"const WELCOME_THEME = \{.*?\};", "", self.SOURCE, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}\b", rest), [])

    def test_welcome_email_has_no_uppercase_or_tracked_labels(self) -> None:
        self.assertNotIn("text-transform", self.SOURCE)
        self.assertNotIn("letter-spacing", self.SOURCE)

if __name__ == "__main__":
    unittest.main()
