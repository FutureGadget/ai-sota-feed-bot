"""Browsed sources: the registry contract and the x_watch collector type."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collectors"))

import collect  # noqa: E402
from pipeline import editorial, judge  # noqa: E402
from pipeline.sources_config import load_sources  # noqa: E402

NOW = datetime(2026, 11, 29, 6, 0, 0, tzinfo=timezone.utc)


def _slot_sources(path: Path, slot: str) -> set[str]:
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    return set(cfg["slots"][slot]["sources"])


def _write_day(base: Path, day: str, posts: list[dict]) -> None:
    (base / "x").mkdir(parents=True, exist_ok=True)
    (base / "x" / f"{day}.json").write_text(json.dumps({"posts": posts}))


def _load_script():
    spec = importlib.util.spec_from_file_location(
        "x_watch_script", ROOT / ".agents" / "skills" / "x-watch" / "scripts" / "x_watch.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class RegistryTest(unittest.TestCase):
    def test_every_browsed_source_is_an_x_watch_entry_named_after_its_handle(self):
        browsed = load_sources("browsed")
        self.assertTrue(browsed)
        for src in browsed:
            self.assertEqual(src["type"], "x_watch")
            self.assertEqual(src["name"], f"x_{src['handle'].lower()}")

    def test_every_x_watch_source_is_mapped_to_the_posts_lane_in_both_configs(self):
        names = {s["name"] for s in load_sources() if s.get("type") == "x_watch"}
        for path in (ROOT / "config" / "ranking.yaml", ROOT / "config" / "presets" / "balanced.yaml"):
            self.assertLessEqual(names, _slot_sources(path, "practitioner_posts"), path.name)

    def test_fetched_and_browsed_registries_do_not_share_names(self):
        fetched = {s["name"] for s in load_sources("fetched")}
        browsed = {s["name"] for s in load_sources("browsed")}
        self.assertTrue(fetched and browsed)
        self.assertFalse(fetched & browsed)

    def test_duplicate_names_across_registries_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            sources = Path(tmp) / "config" / "sources"
            sources.mkdir(parents=True)
            (sources / "fetched.yaml").write_text("sources:\n  - name: a\n    type: rss\n")
            (sources / "browsed.yaml").write_text("sources:\n  - name: a\n    type: x_watch\n")
            with self.assertRaisesRegex(ValueError, "duplicate_source_name:a"):
                load_sources(root=Path(tmp))

    def test_every_x_watch_source_has_a_short_bio_in_every_language(self):
        codes = {loc["code"] for loc in json.loads((ROOT / "config" / "locales.json").read_text())["locales"]}
        for src in load_sources():
            if src.get("type") != "x_watch":
                continue
            bio = src.get("bio")
            self.assertIsInstance(bio, dict, src["name"])
            self.assertEqual(set(bio), codes, src["name"])
            for code, text in bio.items():
                where = f"{src['name']}.bio.{code}"
                self.assertIsInstance(text, str, where)
                self.assertTrue(text.strip(), where)
                self.assertNotIn("\n", text, where)
                self.assertLessEqual(len(text), 70, where)
                self.assertNotIn("\u2014", text, where)  # no em dash

    def test_x_sources_get_the_practitioner_role(self):
        self.assertEqual(editorial.source_role("x_karpathy"), "practitioner")

    def test_a_vendor_x_account_gets_the_first_party_role(self):
        self.assertEqual(editorial.source_role("x_googlecloudtech"), "first_party")

    def test_every_kinds_filter_is_a_non_empty_list_of_known_post_kinds(self):
        known = _load_script().KINDS
        for src in load_sources("browsed"):
            if "kinds" not in src:
                continue
            kinds = src["kinds"]
            self.assertIsInstance(kinds, list, src["name"])
            self.assertTrue(kinds, src["name"])
            self.assertLessEqual(set(kinds), known, src["name"])


class XWatchCollectorTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        patcher = mock.patch.object(collect.sources_config, "BROWSED_DATA_DIR", self.base)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_reads_the_handles_posts_from_recent_day_files(self):
        long_line = "Agents " + "word " * 40
        _write_day(self.base, "2026-11-29", [
            {"handle": "karpathy", "author": "Andrej Karpathy", "url": "https://x.com/karpathy/status/2",
             "text": f"{long_line}\nsecond line", "published": "2026-11-29T01:00:00Z",
             "quoted": {"handle": "@simonw", "text": "quoted text", "url": "https://x.com/simonw/status/9"}},
            {"handle": "bcherny", "url": "https://x.com/bcherny/status/3", "text": "not mine"},
        ])
        _write_day(self.base, "2026-11-28", [
            {"handle": "Karpathy", "url": "https://x.com/karpathy/status/1", "text": "older post"},
            {"handle": "karpathy", "url": "https://x.com/karpathy/status/2", "text": "duplicate"},
        ])
        _write_day(self.base, "2026-11-25", [
            {"handle": "karpathy", "url": "https://x.com/karpathy/status/0", "text": "outside lookback"},
        ])

        items = collect.collect_from_x_watch({"name": "x_karpathy", "type": "x_watch", "handle": "karpathy"}, NOW)

        self.assertEqual([i["url"] for i in items],
                         ["https://x.com/karpathy/status/2", "https://x.com/karpathy/status/1"])
        first = items[0]
        self.assertTrue(first["title"].endswith("…"))
        self.assertLessEqual(len(first["title"]), collect.X_TITLE_CHARS + 1)
        self.assertIn("second line", first["summary"])
        self.assertIn("Quoting @simonw: quoted text (https://x.com/simonw/status/9)", first["summary"])
        self.assertEqual(first["publisher_name"], "Andrej Karpathy (@karpathy)")
        self.assertEqual(first["publisher_domain"], "x.com")
        self.assertEqual(items[1]["published"], NOW.isoformat())
        self.assertEqual({i["type"] for i in items}, {"opinion"})

    def test_byline_drops_the_symbols_pinned_to_an_x_name(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "mitsuhiko", "author": "Armin Ronacher ⇌", "url": "https://x.com/mitsuhiko/status/1",
             "published": "2026-11-29T01:00:00Z", "text": "a post"},
            {"handle": "mitsuhiko", "author": "\U0001f1f8\U0001f1ec swyx ✨️", "url": "https://x.com/mitsuhiko/status/2",
             "published": "2026-11-29T02:00:00Z", "text": "another post"},
            {"handle": "mitsuhiko", "author": "⇌", "url": "https://x.com/mitsuhiko/status/3",
             "published": "2026-11-29T03:00:00Z", "text": "a third post"},
        ])
        items = collect.collect_from_x_watch({"handle": "mitsuhiko"}, NOW)
        self.assertEqual(
            [i["publisher_name"] for i in items],
            ["Armin Ronacher (@mitsuhiko)", "swyx (@mitsuhiko)", "@mitsuhiko"],
        )

    def test_split_links_and_mentions_are_rejoined_and_kept_out_of_the_title(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "HamelHusain", "author": "Hamel Husain", "url": "https://x.com/HamelHusain/status/7",
             "published": "2026-11-29T01:00:00Z",
             "text": "This is the Industrial-Evals complex \n\n\nhttps://\nx.com/hamelhusain/st\natus/2128236595153379436\n…"},
            {"handle": "HamelHusain", "url": "https://x.com/HamelHusain/status/8", "published": "2026-11-29T02:00:00Z",
             "text": "AI benchmarks need error bars. \n@xeophon\n :  \"most people ignore it\""},
            {"handle": "HamelHusain", "url": "https://x.com/HamelHusain/status/9", "published": "2026-11-29T03:00:00Z",
             "text": "https://\nexample.com/evals", "link": {"title": "Evals FAQ", "domain": "example.com"}},
            {"handle": "HamelHusain", "url": "https://x.com/HamelHusain/status/6", "published": "2026-11-29T04:00:00Z",
             "text": ". \n@xeophon\n describes the Evals-Industrial Complex."},
        ])
        items = {i["url"][-1]: i for i in collect.collect_from_x_watch({"handle": "hamelhusain"}, NOW)}

        self.assertEqual(items["7"]["title"], "This is the Industrial-Evals complex")
        self.assertIn("https://x.com/hamelhusain/status/2128236595153379436", items["7"]["summary"])
        self.assertNotIn("…", items["7"]["summary"])
        self.assertEqual(items["8"]["title"], 'AI benchmarks need error bars. @xeophon : "most people ignore it"')
        self.assertEqual(items["9"]["title"], "Evals FAQ")
        self.assertEqual(items["6"]["title"], "@xeophon describes the Evals-Industrial Complex.")
        self.assertEqual(items["7"]["publisher_name"], "Hamel Husain (@HamelHusain)")

    def test_link_card_thread_and_quoted_author_are_evidence(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "thorstenball", "author": "Thorsten Ball", "url": "https://x.com/thorstenball/status/4",
             "published": "2026-11-29T01:00:00Z", "text": "Yes. This.",
             "quoted": {"handle": "simonw", "author": "Simon Willison", "text": "Agents should attach proof.",
                        "url": "https://x.com/simonw/status/3"},
             "link": {"title": "Proof of correctness for agent PRs", "domain": "simonwillison.net"},
             "thread": ["Second post of the thread.", "Third post."]},
        ])
        summary = collect.collect_from_x_watch({"handle": "thorstenball"}, NOW)[0]["summary"]

        self.assertIn("Quoting Simon Willison (@simonw): Agents should attach proof.", summary)
        self.assertIn("Shared link: Proof of correctness for agent PRs (simonwillison.net)", summary)
        self.assertIn("The thread continues:\nSecond post of the thread.\nThird post.", summary)

    def test_a_quote_without_its_author_is_not_attributed_to_a_bare_at_sign(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "swyx", "url": "https://x.com/swyx/status/5", "published": "2026-11-29T01:00:00Z",
             "text": "Big surprise to me.", "quoted": {"handle": "", "text": "What data goes into post-training?"}},
        ])
        summary = collect.collect_from_x_watch({"handle": "swyx"}, NOW)[0]["summary"]

        self.assertIn("Quoting a post: What data goes into post-training?", summary)
        self.assertNotIn("Quoting @:", summary)

    def test_the_judge_reads_the_quote_link_card_and_thread_under_the_opinion_rubric(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "thorstenball", "author": "Thorsten Ball", "url": "https://x.com/thorstenball/status/4",
             "published": "2026-11-29T01:00:00Z", "text": "Yes. This.",
             "quoted": {"handle": "simonw", "text": "Agents should attach proof."},
             "link": {"title": "Proof of correctness for agent PRs", "domain": "simonwillison.net"},
             "thread": ["Second post of the thread."]},
        ])
        item = collect.collect_from_x_watch({"handle": "thorstenball"}, NOW)[0]

        payload = judge.build_systemone_payload(item, judge.load_judge_config())

        self.assertIn("Quoting @simonw: Agents should attach proof.", payload["state"])
        self.assertIn("Shared link: Proof of correctness for agent PRs (simonwillison.net)", payload["state"])
        self.assertIn("The thread continues:\nSecond post of the thread.", payload["state"])
        self.assertIn("filler", payload["questions"])

    def test_an_article_keeps_its_own_title(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "poteto", "url": "https://x.com/poteto/status/5", "kind": "article",
             "title": "Automate Anything with Grok Bot", "text": "Automation can be hard."},
        ])
        items = collect.collect_from_x_watch({"handle": "poteto"}, NOW)
        self.assertEqual(items[0]["title"], "Automate Anything with Grok Bot")
        self.assertEqual(items[0]["summary"], "Automation can be hard.")

    def test_kinds_keeps_only_the_listed_post_kinds(self):
        _write_day(self.base, "2026-11-29", [
            {"handle": "GoogleCloudTech", "url": "https://x.com/GoogleCloudTech/status/1", "kind": "article",
             "title": "How Google engineers build production AI agent loops", "text": "Agent loops."},
            {"handle": "GoogleCloudTech", "url": "https://x.com/GoogleCloudTech/status/2", "kind": "post",
             "text": "Try our new product."},
            {"handle": "GoogleCloudTech", "url": "https://x.com/GoogleCloudTech/status/3", "kind": "quote",
             "text": "Great launch.", "quoted": {"handle": "googlecloud", "text": "Launch."}},
            {"handle": "GoogleCloudTech", "url": "https://x.com/GoogleCloudTech/status/4", "text": "No kind."},
        ])
        source = {"name": "x_googlecloudtech", "type": "x_watch", "handle": "GoogleCloudTech"}

        articles = collect.collect_from_x_watch(dict(source, kinds=["article"]), NOW)
        every = collect.collect_from_x_watch(source, NOW)
        plain = collect.collect_from_x_watch(dict(source, kinds=["post"]), NOW)

        self.assertEqual([(i["url"], i["title"]) for i in articles],
                         [("https://x.com/GoogleCloudTech/status/1",
                           "How Google engineers build production AI agent loops")])
        self.assertEqual([i["url"][-1] for i in every], ["1", "2", "3", "4"])
        self.assertEqual([i["url"][-1] for i in plain], ["2", "4"])

    def test_returns_nothing_when_no_day_file_exists(self):
        self.assertEqual(collect.collect_from_x_watch({"handle": "karpathy"}, NOW), [])


class XWatchScriptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.mod = _load_script()
        patcher = mock.patch.object(self.mod, "X_DIR", self.base / "x")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, *argv) -> tuple[int, str]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.mod.main(list(argv), now=NOW)
        return code, out.getvalue()

    def test_merge_validates_then_merges_idempotently(self):
        posts = self.base / "posts.json"
        posts.write_text(json.dumps([{"handle": "KARPATHY", "url": "https://x.com/karpathy/status/12",
                                      "text": "hi", "published": "2026-11-29T01:00:00+00:00"}]))
        self.assertEqual(self._run("merge", "--in", str(posts))[0], 0)
        code, out = self._run("merge", "--in", str(posts))
        self.assertEqual(code, 0)
        self.assertIn("added=0 total=1", out)
        saved = json.loads((self.base / "x" / "2026-11-29.json").read_text())["posts"]
        self.assertEqual([p["handle"] for p in saved], ["karpathy"])
        self.assertEqual(self._run("check")[0], 0)

    def test_merge_rejects_unknown_accounts_and_mismatched_urls(self):
        posts = self.base / "posts.json"
        posts.write_text(json.dumps([
            {"handle": "nobody", "url": "https://x.com/nobody/status/1", "text": "x",
             "published": "2026-11-29T01:00:00Z"},
            {"handle": "karpathy", "url": "https://x.com/bcherny/status/1", "text": "x",
             "published": "2026-11-29"},
        ]))
        code, out = self._run("merge", "--in", str(posts))
        self.assertEqual(code, 1)
        self.assertIn("unknown_handle:nobody", out)
        self.assertIn("bad_url:https://x.com/bcherny/status/1", out)
        self.assertIn("bad_published", out)
        self.assertFalse((self.base / "x").exists())

    def test_articles_need_a_title_and_a_capped_excerpt(self):
        posts = self.base / "posts.json"
        base = {"handle": "poteto", "url": "https://x.com/poteto/status/5", "kind": "article",
                "published": "2026-11-29T01:00:00Z"}
        posts.write_text(json.dumps([dict(base, text="x" * 1501)]))
        code, out = self._run("merge", "--in", str(posts))
        self.assertEqual(code, 1)
        self.assertIn("article_without_title", out)
        self.assertIn("article_text_over_1500", out)
        posts.write_text(json.dumps([dict(base, title="Automate Anything", text="body " * 100)]))
        self.assertEqual(self._run("merge", "--in", str(posts))[0], 0)

    def test_link_card_and_thread_are_optional_but_checked(self):
        posts = self.base / "posts.json"
        base = {"handle": "thorstenball", "url": "https://x.com/thorstenball/status/5", "text": "Yes.",
                "published": "2026-11-29T01:00:00Z"}
        posts.write_text(json.dumps([
            dict(base, link={"title": "", "domain": ""}),
            dict(base, url="https://x.com/thorstenball/status/6", thread=["ok", ""]),
            dict(base, url="https://x.com/thorstenball/status/7", thread=["x" * 1000, "y" * 501]),
        ]))
        code, out = self._run("merge", "--in", str(posts))
        self.assertEqual(code, 1)
        self.assertIn("bad_link:https://x.com/thorstenball/status/5", out)
        self.assertIn("bad_thread:https://x.com/thorstenball/status/6", out)
        self.assertIn("thread_text_over_1500:https://x.com/thorstenball/status/7", out)

        posts.write_text(json.dumps([
            base,
            dict(base, url="https://x.com/thorstenball/status/8", link={"title": "Proof", "domain": "example.com"},
                 thread=["second", "third"], quoted={"handle": "simonw", "author": "Simon", "text": "q"}),
        ]))
        self.assertEqual(self._run("merge", "--in", str(posts))[0], 0)
        self.assertEqual(self._run("check")[0], 0)

    def test_plan_starts_each_account_after_its_newest_saved_post(self):
        _write_day(self.base, "2026-11-28", [
            {"handle": "karpathy", "url": "https://x.com/karpathy/status/1", "text": "a",
             "published": "2026-11-28T20:00:00+00:00"},
        ])
        code, out = self._run("plan")
        self.assertEqual(code, 0)
        by_handle = {a["handle"]: a for a in json.loads(out)["accounts"]}
        self.assertEqual(by_handle["karpathy"]["since"], "2026-11-28T20:00:00+00:00")
        self.assertEqual(by_handle["bcherny"]["since"], "2026-11-27T06:00:00+00:00")
        self.assertEqual(by_handle["HamelHusain"]["url"], "https://x.com/HamelHusain")


if __name__ == "__main__":
    unittest.main()
