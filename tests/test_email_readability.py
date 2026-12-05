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

import publish.email_copy as copy  # noqa: E402
import publish.email_design as design  # noqa: E402
import publish.publish_email as email  # noqa: E402
import publish.publish_follows as follows  # noqa: E402

DAILY_ID = "2026-12-01"
WEEKLY_ID = "2026-W49"
HEX = re.compile(r"(?<![&\w])#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?\b")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐✅]")
PREHEADER = re.compile(r'<div style="display:none.*?</div>', re.S)
# Everything that renders an email. Colours come only from config/email_theme.json.
EMAIL_SOURCES = (*sorted((ROOT / "publish").glob("*.py")), ROOT / "api" / "subscribe.js")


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

    def test_the_theme_file_is_the_only_source_of_colour(self):
        for path in EMAIL_SOURCES:
            self.assertEqual(HEX.findall(path.read_text(encoding="utf-8")), [], path.relative_to(ROOT))
        allowed = {light for light, _ in design.THEME.values()} | {dark for _, dark in design.THEME.values()}
        for name, _, body in self.rendered:
            self.assertLessEqual({h.lower() for h in HEX.findall(body)}, allowed, name)

    def test_every_text_role_clears_4_5_to_1_on_every_surface(self):
        for scheme in (0, 1):
            for surface in ("bg", "wash"):
                for role in ("text", "body", "muted", "accent"):
                    ratio = contrast(design.THEME[role][scheme], design.THEME[surface][scheme])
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
            self.assertRegex(body, r"<h1 style=\"[^\"]*font-size:(30|26|20)px", name)
        daily = dict((n, b) for n, _, b in self.rendered)["daily-en"]
        self.assertIn(design.styles("en")["body"], daily)
        self.assertIn("font-size:16px", design.styles("en")["body"])
        self.assertIn("font-size:14px", design.styles("en")["meta"])
        self.assertIn("font-size:18px", design.styles("en")["item"])
        self.assertIn("font-size:22px", design.styles("en")["theme"])
        self.assertIn("font-size:30px", design.styles("en")["title"])
        # Hangul and Han glyphs are wider: at the Latin size a Chinese weekly
        # title split a word across lines.
        for locale in ("ko", "zh-tw"):
            self.assertIn("font-size:26px", design.styles(locale)["title"])

    def test_line_height_and_wrapping_follow_the_script(self):
        for locale in email.LOCALES:
            e = email.locales.get(locale).email
            cjk = locale in ("ko", "zh-tw")
            self.assertEqual(e["lead"], 1.7 if cjk else 1.55, locale)
            self.assertEqual(e["title_lead"], 1.4 if cjk else 1.3, locale)
            self.assertIn(f"line-height:{e['lead']}", design.styles(locale)["body"])
            self.assertIn(f"line-height:{e['title_lead']}", design.styles(locale)["item"])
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

    def test_headings_and_labels_use_words_not_emoji(self):
        for path in sorted((ROOT / "config" / "email").glob("*.json")):
            self.assertEqual(EMOJI.findall(path.read_text(encoding="utf-8")), [], path.name)
        for name, _, body in self.rendered:
            for heading in re.findall(r"<h[12][^>]*>(.*?)</h[12]>", body, re.S):
                self.assertIsNone(EMOJI.search(heading), f"{name}: {heading}")

    def test_no_email_carries_a_feedback_link(self):
        # A vote link opens the site in a browser, which pulls the reader out
        # of a brief meant to be finished in the inbox (removed 2026-12-05).
        for name, _, body in self.rendered:
            self.assertNotIn("fb=", body, name)

    def test_footer_links_each_get_their_own_32px_row(self):
        daily = dict((n, b) for n, _, b in self.rendered)["daily-en"]
        footer = daily[daily.rindex("border-top:1px solid"):]
        links = re.findall(r'<a href="[^"]*" style="([^"]*)"', footer)
        self.assertGreaterEqual(len(links), 3)
        for style in links:
            self.assertIn("display:block;padding:6px 0;font-size:14px;line-height:20px", style)
            self.assertIn("text-decoration:underline", style)


class FrontPageStyleTest(unittest.TestCase):
    """Direction A, "Front page" (2026-12-05): masthead, numbered stories,
    progress rules, label face per language."""

    @classmethod
    def setUpClass(cls):
        cls.rendered = {name: (locale, body) for name, locale, body in editions()}
        cls.day = json.loads((ROOT / "data" / "daily" / f"{DAILY_ID}.json").read_text(encoding="utf-8"))

    def test_story_numbers_run_from_01_to_n_without_gaps(self):
        for locale in email.LOCALES:
            body = self.rendered[f"daily-{locale}"][1]
            numbers = re.findall(r'<td width="36"[^>]*>(\d+)</td>', body)
            total = sum(len(c["articles"]) for c in self.day["categories"])
            self.assertEqual(numbers, [f"{i:02d}" for i in range(1, total + 1)], locale)

    def test_lead_stories_number_in_accent_and_headlines_in_muted(self):
        body = self.rendered["daily-en"][1]
        cells = re.findall(r'<td width="36" style="([^"]*)"[^>]*>(\d+)</td>', body)
        firsts = {sum(len(c["articles"]) for c in self.day["categories"][:i]) + 1 for i in range(len(self.day["categories"]))}
        for style, number in cells:
            colour = design.INK["accent"] if int(number) in firsts else design.INK["muted"]
            self.assertIn(f"color:{colour}", style, number)
            self.assertIn(design.FONTS["mono"], style, number)

    def test_each_theme_has_a_progress_rule_filled_through_itself(self):
        filled, empty = (f"border-top:3px solid {design.INK[r]}" for r in ("text", "border"))
        for locale in email.LOCALES:
            body = self.rendered[f"daily-{locale}"][1]
            bars = re.findall(r'<table[^>]*table-layout:fixed[^>]*><tr>(.*?)</tr></table>', body)
            total = len(self.day["categories"])
            self.assertEqual(len(bars), total, locale)
            for idx, bar in enumerate(bars, 1):
                self.assertEqual((bar.count(filled), bar.count(empty)), (idx, total - idx), f"{locale} theme {idx}")

    def test_labels_use_mono_in_english_and_russian_and_sans_in_korean_and_chinese(self):
        mono = f"font-family:{design.FONTS['mono']}"
        for locale, face in (("en", "mono"), ("ru", "mono"), ("ko", "sans"), ("zh-tw", "sans")):
            self.assertEqual(email.locales.get(locale).email["label_face"], face)
            st = design.styles(locale)
            for role in ("label", "kicker", "kicker_accent"):
                self.assertEqual(mono in st[role], face == "mono", f"{locale} {role}")
            self.assertIn(mono, st["number"], locale)
            self.assertNotIn(mono, st["body"], locale)
            source = design.source_line(st, "vLLM Blog")
            self.assertIn(source.split(">")[0], self.rendered[f"daily-{locale}"][1], locale)
            self.assertEqual(mono in source, face == "mono", f"{locale} source line")

    def test_masthead_and_end_marker_rules(self):
        text = design.INK["text"]
        double = rf'border-top:3px solid {text}"[^>]*></div><div style="margin-top:2px;border-top:1px solid {text}"'
        for name, (locale, body) in self.rendered.items():
            self.assertRegex(body, double, name)
            end = body.index(copy._t(locale, "caught_up_weekly" if name.startswith("weekly") else "caught_up"))
            self.assertIn(f"border-top:1px solid {text}", body[end - 400:end], name)
            self.assertIn(f"border-top:3px solid {text}", body[end:end + 200], name)
        self.assertRegex(follow_alert(), double)

    def test_summary_is_a_list_of_accent_squares(self):
        body = self.rendered["daily-en"][1]
        self.assertRegex(body, r'<ul style="[^"]*list-style-type:square')
        for h in self.day["highlights"]:
            self.assertIn(f'<li style="margin:6px 0;color:{design.INK["accent"]}"', body)
            self.assertIn(email.html.escape(email.clean(h, 200)), body)

    def test_plain_text_keeps_numbers_bullets_and_sections(self):
        text = design.html_to_text(self.rendered["daily-en"][1])
        self.assertIn("\n- " + self.day["highlights"][0][:40], text)
        first = self.day["categories"][0]["articles"][0]["title"]
        self.assertIn(f"\n01 {email.clean(first, 140)[:40]}", text)
        self.assertIn("\n\nTheme 2 of", text)
        weekly = design.html_to_text(self.rendered["weekly-en"][1])
        self.assertRegex(weekly, r"\n\nHighlights\n- ")
        self.assertIn("\n\nBy theme\n", weekly)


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
        self.assertIn(design.styles("en")["item"], body)
        self.assertIn(design.styles("en")["body"], body)
        self.assertIn("+2 more on the live feed", body)
        self.assertIn("See what changed", design.html_to_text(body))



class WelcomeEmailThemeTest(unittest.TestCase):
    """api/subscribe.js imports config/email_theme.json; the source-scan test
    above keeps it from defining a colour of its own, and
    tests/test_email_theme.mjs checks the colours it renders."""

    SOURCE = (Path(__file__).resolve().parents[1] / "api" / "subscribe.js").read_text(encoding="utf-8")

    def test_welcome_email_has_no_uppercase_or_tracked_labels(self) -> None:
        self.assertNotIn("text-transform", self.SOURCE)
        self.assertNotIn("letter-spacing", self.SOURCE)

if __name__ == "__main__":
    unittest.main()
