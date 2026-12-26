"""The HTML of /playbook, /models, /models/compare and /storylines is what their scripts draw.

``pipeline/page_seeds.py`` writes the default view of each page into the page,
and the page's script draws it again on load. These tests run each script on
the same committed data (``tests/fixtures/page_script.mjs``) and compare the two, so a
change to one of them alone fails here.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch
from datetime import timedelta
from html import unescape
from html.parser import HTMLParser

from pipeline import page_seeds, render_home
from pipeline import render_static_pages as render

DATA = render.ROOT / "data"
HAS_NODE = shutil.which("node") is not None


class _Flat(HTMLParser):
    """A page's tags and words, without the white space between them."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []

    def handle_starttag(self, tag, attrs) -> None:
        self.out.append(f"<{tag} " + " ".join(f"{k}={v or ''}" for k, v in sorted(attrs)) + ">")

    def handle_endtag(self, tag) -> None:
        self.out.append(f"</{tag}>")

    def handle_data(self, data) -> None:
        if self.out and not self.out[-1].startswith("<"):
            self.out[-1] += data
        else:
            self.out.append(data)


def flat(html: str) -> list[str]:
    parser = _Flat()
    parser.feed(html)
    parser.close()
    return [text for text in (" ".join(part.split()) for part in parser.out) if text]


def draw(file: str, data: dict, now=None) -> dict[str, str]:
    """What the page's script leaves in each element."""
    payload = json.dumps({"data": data, "now": now and int(now.timestamp() * 1000)})
    done = subprocess.run(
        ["node", "tests/fixtures/page_script.mjs", file],
        input=payload, capture_output=True, text=True, encoding="utf-8", cwd=render.ROOT, env={**os.environ, "TZ": "UTC"},
    )
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


@unittest.skipUnless(HAS_NODE, "node is not installed")
class SeedMatchesScriptTest(unittest.TestCase):
    maxDiff = 3000

    @classmethod
    def setUpClass(cls) -> None:
        artifact = render.load_models_artifact()
        cls.models = {**artifact, "models": [dict(m) for m in artifact["models"]]}

    def check(self, seed: str, drawn: str) -> None:
        self.assertGreater(len(flat(seed)), 0)
        self.assertEqual(flat(seed), flat(drawn))

    def test_playbook_in_every_language(self) -> None:
        for code in render_home.page_locales("playbook"):
            with self.subTest(code=code):
                blocks = page_seeds.playbook_blocks(DATA, code)
                page = str(render_home.output_path(code, "playbook").relative_to(render.ROOT))
                drawn = draw(page, page_seeds.playbook_edition(DATA, code))
                # Whether a Chinese date has a space before the weekday depends on the ICU version.
                self.check(blocks["playbook"].replace(" 星期", "星期"), drawn["edition"].replace(" 星期", "星期"))
                self.check(blocks["playbook-meta"], drawn["meta"])

    def test_a_source_that_is_a_bare_domain_is_linked_as_written(self) -> None:
        edition = page_seeds.playbook_edition(DATA, "en")
        edition = {**edition, "cards": [{**edition["cards"][0], "source_url": "https://a.example"}, {**edition["cards"][0], "source_url": "https://a.example/?q='x'&b=1"}]}
        with patch.object(page_seeds, "playbook_edition", return_value=edition):
            seed = page_seeds.playbook_blocks(DATA, "en")["playbook"]
        self.assertIn('href="https://a.example"', seed)
        self.check(seed, draw("web/playbook.html", edition)["edition"])

    def test_model_list(self) -> None:
        blocks = page_seeds.models_blocks(self.models)
        if not blocks:
            self.skipTest("no Artificial Analysis scores today; the page keeps its last ranked list")
        drawn = draw("web/models.html", self.models)
        self.check(blocks["models"], drawn["radar"])
        self.check(blocks["models-meta"], drawn["meta"])

    def test_model_list_of_awkward_rows(self) -> None:
        base = {"organization": None, "open_weights": None, "joined_sources": ["openrouter"], "variant_label": None}
        rows = [
            {**base, "url_slug": "tie", "name": "Tie <b>", "aa_intelligence_index": 40.25, "price_input_per_1m": 0.125, "open_weights": True},
            {**base, "url_slug": "tie", "name": "Tie", "variant_label": "low", "aa_intelligence_index": 39},
            {**base, "url_slug": "new", "name": "New", "aa_intelligence_index": 38, "new": {"basis": "released", "date": "2026-12-21"}},
            {**base, "url_slug": "listed", "name": "Listed", "new": {"basis": "listed", "date": "2026-12-24"}},
            {**base, "url_slug": "ten", "name": "Ten", "aa_intelligence_index": 40.25, "price_input_per_1m": 10, "pricing": {"request_usd": 0.01, "context_length": 999999}},
            {**base, "url_slug": "stale", "name": "Stale", "aa_intelligence_index": 5, "price_input_per_1m": None,
             "pricing": {"stale": True, "rates": {"input": 3}, "checked_at": "2026-12-01T00:00:00Z", "context_length": 1048576}},
            {**base, "url_slug": "swe", "name": "Swe", "deepswe_pass_at_1": 0.5, "deepswe_cost_per_task_usd": 0.0125, "deepswe_effort": "high",
             "frontier": {"deepswe_pass_at_1": {"on_frontier": True, "qualifying_metric_value": 0.4625, "qualifying_cost": 3.475, "qualifying_variant": "max"},
                          "aa_intelligence_index": {"on_frontier": True, "cost_basis": "per_token_price_proxy"}}},
        ]
        artifact = {"models": rows, "sources": {}, "generated_at": "2026-12-25T00:00:00+00:00"}
        self.check(page_seeds.models_blocks(artifact)["models"], draw("web/models.html", artifact)["radar"])

    def test_compare_table(self) -> None:
        now = page_seeds.parse_time(self.models["sources"]["openrouter"]["catalog_checked_at"]) + timedelta(seconds=1)
        blocks = page_seeds.compare_blocks(self.models)
        drawn = draw("web/model-comparison.mjs", self.models, now)
        # The script opens a panel where the HTML, which has none, links to the model's page.
        table = re.sub(r'<button type="button" data-inspect="([^"]+)">(.*?)</button>', r'<a href="/models/\1" data-inspect="\1">\2</a>', drawn["prices"])
        self.check(blocks["compare-prices"], table)
        self.check(blocks["compare-mix"], drawn["assumptions"])
        self.check(blocks["compare-coverage"], drawn["coverage"])

    def test_no_storylines(self) -> None:
        index = {"storylines": [], "generated_at": "2026-12-25T00:00:00+00:00"}
        blocks, drawn = page_seeds.storylines_blocks(index), draw("web/storyline.html", index)
        self.check(blocks["storylines"], drawn["content"])
        self.check(blocks["storylines-meta"], drawn["meta"])

    def test_storylines(self) -> None:
        index = json.loads((DATA / "storylines" / "index.json").read_text(encoding="utf-8"))
        blocks = page_seeds.storylines_blocks(index)
        drawn = draw("web/storyline.html", index, page_seeds.parse_time(index["generated_at"]))

        def settled(html: str) -> str:
            # The HTML dates an update; the script says how long ago it was.
            html = re.sub(r"updated (today|yesterday|\d+ days ago|[A-Z][a-z]{2} \d+)</span>", "updated</span>", html)
            return re.sub(r"flex:([\d.]+)", lambda m: f"flex:{float(m.group(1)):.3f}", html)

        self.check(settled(blocks["storylines"]), settled(drawn["content"]))
        self.check(blocks["storylines-meta"], drawn["meta"])


class SeededPagesTest(unittest.TestCase):
    def test_every_region_is_in_its_page_and_holds_content(self) -> None:
        for page, regions in render_home.PAGE_SEEDS.items():
            paths = [render_home.output_path(code, page) for code in render_home.page_locales(page)] if page in render_home.PAGES else [render_home.WEB_DIR / f"{page}.html"]
            for path in paths:
                html = path.read_text(encoding="utf-8")
                for region in regions:
                    with self.subTest(page=str(path.relative_to(render.ROOT)), region=region):
                        block = render_home.seed_region(html, region)
                        self.assertIsNotNone(block)
                        self.assertNotIn("state-loading", block)
                        self.assertGreater(len(block), len(render_home.seed(region, "")))

    def test_nothing_to_show_keeps_the_page(self) -> None:
        self.assertEqual(page_seeds.models_blocks({"models": []}), {})
        self.assertEqual(page_seeds.compare_blocks({"models": []}), {})
        self.assertEqual(page_seeds.storylines_blocks({}), {})
        self.assertEqual(render_home.render_shell("models", {}), render_home.render_shell("models"))

    def test_every_technique_is_listed_under_a_topic_that_has_a_page(self) -> None:
        for code in render_home.page_locales("playbook"):
            block = page_seeds.playbook_blocks(DATA, code)["playbook-topics"]
            cards = page_seeds.topic_links.published_cards(DATA)
            self.assertEqual(block.count("<li"), len(cards))
            for href in re.findall(r'<h3><a href="([^"]+)"', block):
                self.assertTrue((render_home.WEB_DIR / f"{href.strip('/')}.html").is_file(), href)
        self.assertIn(next(iter(cards.values()))["title"].split()[0], unescape(block))


if __name__ == "__main__":
    unittest.main()
