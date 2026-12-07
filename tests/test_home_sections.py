"""The home sections payload (pipeline/home_sections.py) and its crawler copy.

Fixture tests build a small data and web tree in a temp dir, so they never read
or write the real one. The committed-page tests check that every home page
carries the sections copy of its language's committed JSON.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import home_sections  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402
import render_static_pages as render  # noqa: E402

DEFAULT = locales.DEFAULT
KO = "ko"
ORDER = ["storylines", "radar", "weekly", "playbook", "map", "foundations", "community"]
ID_FORMAT = {
    "storylines": r"storylines:[a-z0-9][a-z0-9-]*",
    "weekly": r"weekly:\d{4}-W\d{2}",
    "playbook": r"playbook:\d{4}-\d{2}-\d{2}",
    "map": r"map:[a-z0-9][a-z0-9-]*",
    "foundations": r"foundations:[a-z0-9][a-z0-9-]*",
    "community": r"community:(daily:\d{4}-\d{2}-\d{2}|weekly:\d{4}-W\d{2})",
}


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _storyline(slug: str, updated: str, **extra) -> dict:
    return {
        "slug": slug, "label": slug.replace("-", " ").title(), "item_count": 4,
        "last_updated": updated,
        "days": [{"date": f"2026-11-{d:02d}", "items": []} for d in range(1, 13)],
        "editorial": {"whats_new": f"What is new in {slug}.", "tldr": "Short."},
        **extra,
    }


def _concept(slug: str, updated: str, **extra) -> dict:
    return {
        "slug": slug, "title": f"Why {slug}?", "question": f"Why {slug}?", "updated": updated,
        "summary": "An answer " + "that keeps going " * 20, "sections": [{"heading": "TL;DR", "html": "<p>x</p>"}],
        **extra,
    }


def _topic(slug: str, entry_dates: list[str], **extra) -> dict:
    return {
        "slug": slug, "title": f"Topic {slug}", "area": "cost", "updated": max(entry_dates),
        "sections": [{"heading": "TL;DR", "html": "<p>x</p>"}],
        "entries": [{"date": d, "title": f"{slug} entry {d}"} for d in entry_dates],
        **extra,
    }


def make_tree(root: Path) -> tuple[Path, Path]:
    """A data dir and a web dir with one of everything, and Korean for some of it."""
    data, web = root / "data", root / "web"
    storylines = {
        "alpha": _storyline("alpha", "2026-12-04T10:00:00+00:00"),
        "beta": _storyline("beta", "2026-12-05T10:00:00+00:00"),
        "gamma": _storyline("gamma", "2026-12-03T10:00:00+00:00"),
        "delta": _storyline("delta", "2026-12-01T10:00:00+00:00"),
        "no-days": _storyline("no-days", "2026-12-06T10:00:00+00:00", days=[]),
    }
    _write(data / "storylines/index.json", {"storylines": [{"slug": s, "latest_title": f"Newest in {s}"} for s in [*storylines, "Bad_Slug"]]})
    for slug, record in storylines.items():
        _write(data / f"storylines/{slug}.json", record)

    _write(data / "models/latest.json", {
        "generated_at": "2026-12-05T21:58:53+00:00",
        "sources": {
            "lmarena": {"available": True, "attribution": "LMArena (arena.ai)", "url": "https://lmarena.example/"},
            "artificial_analysis": {"available": True, "attribution": "Artificial Analysis", "url": "https://artificialanalysis.ai/"},
            "deepswe": {"available": True, "attribution": "DeepSWE / Datacurve (https://deepswe.datacurve.ai/) - cost", "url": "https://deepswe.example/"},
        },
        "models": [
            {"slug": "qwenhigh", "base_slug": "qwen", "name": "Qwen (High)", "display_name": "Qwen", "url_slug": "qwen",
             "release_date": "2026-12-04", "aa_intelligence_index": 40.0, "organization": "alibaba", "open_weights": True},
            {"slug": "qwenmax", "base_slug": "qwen", "name": "Qwen (Max)", "display_name": "Qwen", "url_slug": "qwen",
             "release_date": "2026-12-03", "aa_intelligence_index": 52.0, "organization": "alibaba", "open_weights": True,
             "price_blended_per_1m": 0.4},
            {"slug": "arena-only", "base_slug": "arena-only", "name": "Arena Only", "url_slug": "arena-only",
             "release_date": "2026-12-02", "arena_elo_overall": 1400.5, "organization": "lab"},
            {"slug": "older", "base_slug": "older", "name": "Older", "release_date": "2026-11-01", "organization": "lab"},
            {"slug": "oldest", "base_slug": "oldest", "name": "Oldest", "release_date": "2026-10-01", "organization": "lab"},
            {"slug": "undated", "base_slug": "undated", "name": "Undated", "release_date": None},
        ],
    })
    now = datetime.now(timezone.utc).isoformat()
    offer = {"provider": "Alibaba", "tag": "alibaba", "rates": {"input": 0.2, "output": 1.0}, "checked_at": now}
    _write(data / "models/pricing.json", {"version": 1, "catalog_checked_at": now, "models": {"alibaba/qwen": {
        "id": "alibaba/qwen", "name": "Qwen", "created": None, "offers": [offer], "checked_at": now,
        "source_url": "https://openrouter.ai/api/v1/models/alibaba/qwen/endpoints", "fingerprint": "f", "catalog_fingerprint": "f",
    }}})
    _write(data / "skills/latest.json", {
        "generated_at": "2026-12-06T02:12:26+00:00",
        "lanes": {"rising": [
            {"id": "acme-tools", "lead": "acme/tools", "stars": 4810, "dominant_capability": "orchestration",
             "reason": "first seen 2026-12-05", "first_seen": "2026-12-05"},
            {"id": "beta-skill", "lead": "beta/skill", "stars": 10, "dominant_capability": "docs-files", "reason": "fast"},
        ]},
    })

    weekly = {"week": "2026-W49", "start": "2026-11-28", "end": "2026-12-04", "title": "Week 49",
              "generated_at": "2026-12-04T21:10:47+00:00", "highlights": ["One.", "Two.", "Three.", "Four."], "article_count": 32,
              "categories": [{"name": "C", "articles": [{"url": "https://a.example/1", "title": "A1"}]}],
              "video": {"youtube_id": "abc123", "duration_s": 167.5, "title": "Video"}}
    older_week = {**weekly, "week": "2026-W48", "start": "2026-11-21", "end": "2026-11-27", "title": "Week 48", "video": None}
    _write(data / "weekly/index.json", [{"week": "2026-W48", "end": "2026-11-27"}, {"week": "2026-W49", "end": "2026-12-04"}])
    _write(data / "weekly/2026-W49.json", weekly)
    _write(data / "weekly/2026-W48.json", older_week)

    cards = [{"id": f"card-{n}", "title": f"Card {n}", "area": "Safety", "problem": "P.", "apply": "A.", "result": "R.", "effort": "low"} for n in range(5)]
    playbook = {"date": "2026-12-01", "title": "Playbook Dec 1", "generated_at": "2026-12-01T10:04:02Z", "cards": cards}
    older_cards = [
        {"id": "old-0", "title": "Old `tool` card", "area": "Evals", "problem": "Old P.", "apply": "Old A.", "result": "Old R.", "effort": "medium"},
        {"title": "No id", "area": "Evals", "problem": "P.", "apply": "A.", "result": "R.", "effort": "low"},
        {"id": "old-blank", "title": "Blank apply", "area": "Evals", "problem": "P.", "apply": " ", "result": "R.", "effort": "low"},
        {"id": "old-1", "title": "Old card 1", "area": "", "problem": "Old P1.", "apply": "Old A1.", "result": "Old R1.", "effort": ""},
    ]
    _write(data / "playbook/index.json", [
        {"date": "2026-11-24"}, {"date": "2026-12-08"}, {"date": "2026-12-01"}, {"date": "2026-11-28"},
    ])
    _write(data / "playbook/2026-12-08.json", {**playbook, "date": "2026-12-08", "cards": []})  # nothing to publish yet
    _write(data / "playbook/2026-12-01.json", playbook)
    _write(data / "playbook/2026-11-28.json", {**playbook, "date": "2026-11-28", "status": "withdrawn",
                                               "cards": [{**cards[0], "id": "withdrawn-0"}]})
    _write(data / "playbook/2026-11-24.json", {**playbook, "date": "2026-11-24", "title": "Playbook Nov 24", "cards": older_cards})

    _write(data / "wiki/index.json", {"nodes": {
        "agent-cost": _topic("agent-cost", ["2026-11-01", "2026-12-04"]),
        "agent-memory": _topic("agent-memory", ["2026-12-02"]),
        "agent-latency": _topic("agent-latency", ["2026-12-03"]),
        "agent-old": _topic("agent-old", ["2026-10-01"]),
        "agent-draft": _topic("agent-draft", ["2026-12-05"], status="draft"),
    }})
    concepts = {
        "context": _concept("context", "2026-12-04", summary="Context is a **lifecycle**, not a *buffer*: see [the guide](https://x.example/) and `web_fetch`."),
        "evals": _concept("evals", "2026-12-02"),
        "sandbox": _concept("sandbox", "2026-11-20"),
        "older": _concept("older", "2026-10-01"),
        "unsectioned": _concept("unsectioned", "2026-12-06", sections=[]),
    }
    _write(data / "foundations/index.json", {"concepts": concepts})

    daily = {"date": "2026-12-05", "title": "Daily", "categories": [{"name": "C", "articles": [{"url": "https://a.example/1", "title": "A1"}]}]}
    _write(data / "daily/2026-12-05.json", daily)
    comment = {"author": "u/top", "score": 388, "body": "Top comment " + "words " * 60, "refs": ["https://a.example/1"]}
    thread = {"style": "reddit", "board": "r/llmdigest", "title": "Thread title", "author": "u/op", "score": 742,
              "body": ["Body."], "refs": ["https://a.example/1"], "comments": [comment, {"author": "u/two", "score": 3, "body": "Two."}]}
    ko_thread = {**thread, "style": "dcinside", "board": "갤러리", "title": "스레드 제목", "author": "ㅇㅇ", "score": None,
                 "comments": [{"author": "ㅇㅇ", "body": "첫 댓글"}]}
    _write(data / "community/daily/2026-12-05.json", {"kind": "daily", "edition": "2026-12-05",
                                                      "generated_at": "2026-12-05T22:40:00+00:00",
                                                      "threads": {"en": thread, "ko": ko_thread}})
    _write(data / "community/index.json", [{"kind": "daily", "edition": "2026-12-05", "period": "2026-12-05",
                                             "generated_at": "2026-12-05T22:40:00+00:00"}])

    # Korean: a current weekly and Playbook, a storyline whose translation is stale,
    # a storyline translation that lacks what is new, a current concept.
    def artifact(kind: str, ident: str, source: dict, **fields) -> None:
        _write(data / f"i18n/{KO}/{kind}/{ident}.json", {"locale": KO, "source_hash": render.i18n_source_hash(source), **fields})

    artifact("weekly", "2026-W49", weekly, title="49주차", highlights=["하나.", "둘.", "셋.", "넷."])
    artifact("playbook", "2026-12-01", playbook, title="플레이북",
             cards=[{**c, "title": f"카드 {n}", "problem": "문제.", "apply": "적용.", "result": "결과."} for n, c in enumerate(cards)])
    artifact("storyline", "beta", {**storylines["beta"], "label": "changed since"}, label="베타", editorial={"whats_new": "베타 소식"})
    artifact("storyline", "alpha", storylines["alpha"], label="알파", editorial={})
    artifact("foundations", "context", concepts["context"], title="왜 컨텍스트?", question=concepts["context"]["question"],
             summary="**한** 줄 답.")
    artifact("topic", "agent-cost", _topic("agent-cost", ["2026-11-01", "2026-12-04"]), title="에이전트 비용")

    for page in ("weekly/2026-W49", "storyline/beta", "topic/agent-cost", "community/daily/2026-12-05", "playbook"):
        (web / KO / f"{page}.html").parent.mkdir(parents=True, exist_ok=True)
        (web / KO / f"{page}.html").write_text("<!doctype html>", encoding="utf-8")
    for page in ("models/qwen", "skills/acme-tools", "og/weekly-2026-W49"):
        path = web / (f"{page}.png" if page.startswith("og/") else f"{page}.html")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    return data, web


class FixtureTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.data, self.web = make_tree(self.root)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def build(self, locale: str = DEFAULT) -> dict:
        return home_sections.build(locale, self.data, self.web)

    def section(self, payload: dict, section_id: str) -> dict:
        return next(s for s in payload["sections"] if s["id"] == section_id)


class ShapeTest(FixtureTestCase):
    def test_sections_come_in_config_order_with_their_config_numbers(self) -> None:
        payload = self.build()
        self.assertEqual((payload["version"], payload["locale"]), (1, DEFAULT))
        self.assertEqual([s["id"] for s in payload["sections"]], ORDER)
        config = {c["id"]: c for c in home_sections.load_config()}
        for section in payload["sections"]:
            with self.subTest(section=section["id"]):
                self.assertEqual(list(section)[:6], ["id", "href", "updated_at", "period_days", "stale_collapses", "tracked"])
                self.assertEqual(section["period_days"], config[section["id"]]["period_days"])
                self.assertEqual(section["stale_collapses"], config[section["id"]]["stale_collapses"])
        self.assertEqual(self.section(payload, "radar")["tracked"], [])

    def test_each_section_shows_its_newest_published_content(self) -> None:
        payload = self.build()
        storylines = self.section(payload, "storylines")
        self.assertEqual([i["id"] for i in storylines["items"]], ["storylines:beta", "storylines:alpha", "storylines:gamma"])
        self.assertEqual(storylines["updated_at"], "2026-12-05T10:00:00+00:00")
        first = storylines["items"][0]
        self.assertEqual(len(first["days"]), 10)
        self.assertEqual(first["days"][-1], "2026-11-12")
        self.assertEqual((first["day_count"], first["item_count"], first["whats_new"]), (12, 4, "What is new in beta."))

        edition = self.section(payload, "weekly")["edition"]
        self.assertEqual((edition["id"], edition["highlights"]), ("weekly:2026-W49", ["One.", "Two.", "Three."]))
        self.assertEqual(edition["image"], "/og/weekly-2026-W49.png")
        self.assertEqual(edition["video"], {"youtube_id": "abc123", "duration_s": 167.5})
        self.assertEqual((edition["title"], edition["article_count"]), ("Week 49", 32))

        playbook = self.section(payload, "playbook")["edition"]
        self.assertEqual((playbook["id"], playbook["card_count"], len(playbook["cards"])), ("playbook:2026-12-01", 5, 3))
        self.assertEqual(list(playbook["cards"][0]), ["title", "area", "problem", "apply", "result", "effort"])

        topics = self.section(payload, "map")
        self.assertEqual([i["id"] for i in topics["items"]], ["map:agent-cost", "map:agent-latency", "map:agent-memory"])
        self.assertEqual((topics["items"][0]["added"], topics["items"][0]["date"]), ("agent-cost entry 2026-12-04", "2026-12-04"))
        self.assertEqual(topics["updated_at"], "2026-12-04")
        self.assertEqual([i["entry_count"] for i in topics["items"]], [2, 1, 1])

        concepts = self.section(payload, "foundations")
        self.assertEqual([i["id"] for i in concepts["items"]], ["foundations:context", "foundations:evals", "foundations:sandbox"])
        self.assertEqual(
            concepts["items"][0]["summary"],
            "Context is a lifecycle, not a buffer: see the guide and web_fetch.",
        )
        self.assertNotIn("answer", concepts["items"][0])
        long_summary = _concept("x", "2026-01-01")["summary"].strip()
        self.assertEqual(concepts["items"][1]["summary"], long_summary)

        thread = self.section(payload, "community")["thread"]
        self.assertEqual(thread["href"], "/community/daily/2026-12-05")
        self.assertEqual((thread["score"], thread["comment_count"]), (742, 2))
        self.assertEqual(thread["top_comment"]["author"], "u/top")

    def test_a_section_with_nothing_published_is_left_out(self) -> None:
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        self.assertEqual(home_sections.build(DEFAULT, empty, self.web)["sections"], [])
        _write(self.data / "community/index.json", [])
        self.assertNotIn("community", [s["id"] for s in self.build()["sections"]], "a post the index leaves out is not published")
        _write(self.data / "community/index.json", [{"kind": "daily", "edition": "2026-12-05", "period": "2026-12-05"}])
        (self.data / "community/daily/2026-12-05.json").unlink()
        self.assertNotIn("community", [s["id"] for s in self.build()["sections"]])

    def test_an_unchanged_tree_writes_the_same_bytes(self) -> None:
        self.assertEqual(home_sections.dumps(self.build(KO)), home_sections.dumps(self.build(KO)))
        home_sections.write(self.data, self.web)
        first = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.web.glob("home-sections*.json")}
        home_sections.write(self.data, self.web)
        second = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.web.glob("home-sections*.json")}
        self.assertEqual(first, second)
        self.assertEqual(sorted(first), sorted(home_sections.output_path(c, self.web).name for c in locales.LOCALES))
        self.assertIn("home-sections.json", first)


class TrackedIdsTest(FixtureTestCase):
    def test_tracked_ids_are_the_shown_items_and_each_has_its_record(self) -> None:
        files = {
            "storylines": "storylines/{}.json", "weekly": "weekly/{}.json", "playbook": "playbook/{}.json",
            "community": "community/{}.json",
        }
        for section in self.build()["sections"]:
            shown = [i["id"] for i in section.get("items") or [section.get("edition") or section.get("thread")] if i]
            with self.subTest(section=section["id"]):
                self.assertEqual(section["tracked"], shown)
            for ident in section["tracked"]:
                with self.subTest(id=ident):
                    self.assertRegex(ident, rf"^{ID_FORMAT[section['id']]}$")
                    key = ident.split(":", 1)[1]
                    if section["id"] in files:
                        self.assertTrue((self.data / files[section["id"]].format(key.replace(":", "/"))).is_file())

    def test_unpublished_records_are_never_tracked(self) -> None:
        tracked = {i for s in self.build()["sections"] for i in s["tracked"]}
        for ident in ("storylines:no-days", "storylines:Bad_Slug", "playbook:2026-12-08", "map:agent-draft", "foundations:unsectioned"):
            self.assertNotIn(ident, tracked)

    def test_every_tracked_id_is_one_the_editorial_catalog_emits(self) -> None:
        script = (
            "import { buildEditorialCatalog, EDITORIAL_SECTIONS } from './lib/editorial-catalog.js';"
            "console.log(JSON.stringify({ids: buildEditorialCatalog(process.env.DATA_DIR).map((i) => i.id),"
            " sections: Object.keys(EDITORIAL_SECTIONS)}));"
        )
        result = subprocess.run(
            ["node", "--input-type=module", "-e", script], cwd=ROOT,
            env={"PATH": os.environ["PATH"], "DATA_DIR": str(self.data)}, capture_output=True, text=True, check=True,
        )
        catalog = json.loads(result.stdout)
        checked = 0
        for section in self.build()["sections"]:
            for ident in section["tracked"]:
                # The catalog lists the community section once its worker adds it.
                if ident.split(":", 1)[0] in catalog["sections"]:
                    checked += 1
                    self.assertIn(ident, catalog["ids"])
        self.assertGreaterEqual(checked, 10)


class LanguageTest(FixtureTestCase):
    def test_the_default_language_marks_nothing(self) -> None:
        payload = json.dumps(self.build())
        self.assertNotIn('"lang"', payload)
        self.assertNotIn("localized_href", payload)

    def test_an_item_with_a_current_translation_of_every_field_is_translated(self) -> None:
        payload = self.build(KO)
        weekly = self.section(payload, "weekly")["edition"]
        self.assertEqual((weekly["title"], weekly["highlights"]), ("49주차", ["하나.", "둘.", "셋."]))
        self.assertNotIn("lang", weekly)
        self.assertEqual(weekly["localized_href"], "/ko/weekly/2026-W49")

        playbook = self.section(payload, "playbook")["edition"]
        self.assertEqual(playbook["cards"][1]["title"], "카드 1")
        self.assertEqual((playbook["cards"][1]["area"], playbook["cards"][1]["effort"]), ("Safety", "low"))
        self.assertEqual(playbook["localized_href"], "/ko/playbook/2026-12-01")
        self.assertNotIn("lang", playbook)

        concept = self.section(payload, "foundations")["items"][0]
        self.assertEqual((concept["question"], concept["summary"]), ("왜 컨텍스트?", "한 줄 답."))
        self.assertNotIn("lang", concept)

        thread = self.section(payload, "community")["thread"]
        self.assertEqual((thread["title"], thread["comment_count"]), ("스레드 제목", 1))
        self.assertNotIn("lang", thread)
        self.assertEqual(thread["localized_href"], "/ko/community/daily/2026-12-05")

    def test_an_item_missing_any_current_translation_stays_wholly_english(self) -> None:
        payload = self.build(KO)
        storylines = {i["id"]: i for i in self.section(payload, "storylines")["items"]}
        stale = storylines["storylines:beta"]  # translated before its label changed
        self.assertEqual((stale["label"], stale["whats_new"], stale["lang"]), ("Beta", "What is new in beta.", "en"))
        self.assertEqual(stale["localized_href"], "/ko/storyline/beta")
        partial = storylines["storylines:alpha"]  # current, but no "what's new"
        self.assertEqual((partial["label"], partial["lang"]), ("Alpha", "en"))
        self.assertNotIn("localized_href", partial)

        # A topic translation has no entries, so its "added" line cannot be shown in Korean.
        topic = self.section(payload, "map")["items"][0]
        self.assertEqual((topic["title"], topic["lang"], topic["localized_href"]), ("Topic agent-cost", "en", "/ko/topic/agent-cost"))
        self.assertEqual(self.section(payload, "foundations")["items"][1]["lang"], "en")

    def test_an_english_copy_in_a_current_artifact_is_not_a_translation(self) -> None:
        # The translator copies a field it was not asked to translate. Such an
        # artifact is current by its source hash and holds English text.
        def rewrite(kind: str, ident: str, **fields) -> None:
            path = self.data / f"i18n/{KO}/{kind}/{ident}.json"
            path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), **fields}, ensure_ascii=False), encoding="utf-8")

        rewrite("storyline", "alpha", editorial={"whats_new": "What is new in alpha.", "tldr": "Short."})
        rewrite("foundations", "context", title="Why context?")
        payload = self.build(KO)

        alpha = next(i for i in self.section(payload, "storylines")["items"] if i["id"] == "storylines:alpha")
        self.assertEqual((alpha["label"], alpha["whats_new"], alpha.get("lang")), ("Alpha", "What is new in alpha.", "en"))
        concept = self.section(payload, "foundations")["items"][0]
        self.assertEqual((concept["question"], concept.get("lang")), ("Why context?", "en"))
        self.assertNotIn("줄 답", concept["summary"], "the whole item is English, not half of it")

    def test_radar_rows_never_carry_a_language(self) -> None:
        # Model and skill names are not translated anywhere, so they are not English text on a localized page.
        for code in locales.LOCALES:
            radar = self.section(self.build(code), "radar")
            for row in radar["models"]["rows"] + radar["skills"]["rows"]:
                with self.subTest(code=code, row=row.get("name") or row.get("id")):
                    self.assertNotIn("lang", row)

    def test_a_language_without_a_thread_shows_the_english_one(self) -> None:
        thread = self.section(self.build("ru"), "community")["thread"]
        self.assertEqual((thread["title"], thread["lang"]), ("Thread title", "en"))
        self.assertNotIn("localized_href", thread)


class RadarTest(FixtureTestCase):
    def test_models_show_one_row_per_base_model_newest_release_first(self) -> None:
        models = self.section(self.build(), "radar")["models"]
        self.assertEqual([r["name"] for r in models["rows"]], ["Qwen", "Arena Only", "Older"])
        qwen = models["rows"][0]
        self.assertEqual((qwen["release_date"], qwen["score"], qwen["score_label"]), ("2026-12-04", 52.0, "AA index"))
        self.assertEqual((qwen["href"], qwen["open_weights"]), ("/models/qwen", True))
        arena = models["rows"][1]
        self.assertEqual((arena["score"], arena["score_label"], arena["href"]), (1400.5, "LMArena Elo", "/models"))
        self.assertEqual((models["rows"][2]["score"], models["rows"][2]["open_weights"]), (None, None))

    def models(self, count: int) -> dict:
        config = [{**c, "models": count} if c["id"] == "radar" else c for c in home_sections.load_config()]
        payload = home_sections.build(DEFAULT, self.data, self.web, config)
        return self.section(payload, "radar")["models"]

    def test_the_price_is_the_one_models_shows(self) -> None:
        rows = self.section(self.build(), "radar")["models"]["rows"]
        # 3 input to 1 output, from the OpenRouter offer; never a benchmark source's price.
        self.assertEqual([r["price_blended_per_1m"] for r in rows], [0.4, None, None])

    def test_attribution_names_the_sources_of_the_shown_numbers_with_their_sites(self) -> None:
        self.assertEqual(self.models(3)["attribution"], [
            {"name": "Artificial Analysis", "url": "https://artificialanalysis.ai/"},
            {"name": "LMArena (arena.ai)", "url": "https://arena.ai/"},
            {"name": "OpenRouter", "url": "https://openrouter.ai/models"},
        ])

    def test_a_source_whose_numbers_are_not_shown_is_not_listed(self) -> None:
        names = [a["name"] for a in self.models(1)["attribution"]]
        self.assertEqual(names, ["Artificial Analysis", "OpenRouter"])  # LMArena is available, its Elo row is not shown
        (self.data / "models/pricing.json").unlink()
        self.assertEqual([a["name"] for a in self.models(3)["attribution"]], ["Artificial Analysis", "LMArena (arena.ai)"])
        self.assertNotIn("DeepSWE", json.dumps(self.models(3)))

    def test_a_shown_score_always_lists_its_source(self) -> None:
        source = {"AA index": "Artificial Analysis", "LMArena Elo": "LMArena (arena.ai)"}
        for count in (1, 2, 3):
            models = self.models(count)
            names = {a["name"] for a in models["attribution"]}
            for row in models["rows"]:
                if row["score"] is not None:
                    with self.subTest(count=count, row=row["name"]):
                        self.assertIn(source[row["score_label"]], names)
            if any(r["price_blended_per_1m"] is not None for r in models["rows"]):
                self.assertIn("OpenRouter", names)

    def test_skills_link_a_family_page_only_when_it_exists(self) -> None:
        skills = self.section(self.build(), "radar")["skills"]
        self.assertEqual([(r["id"], r["href"]) for r in skills["rows"]], [("acme-tools", "/skills/acme-tools"), ("beta-skill", "/skills")])
        self.assertEqual(skills["rows"][0]["capability_label"], "Orchestration")
        self.assertEqual([r["first_seen"] for r in skills["rows"]], ["2026-12-05", None])
        self.assertNotIn("reason", skills["rows"][0])


class TopCommentTest(FixtureTestCase):
    def body_of(self, body: str) -> str:
        path = self.data / "community/daily/2026-12-05.json"
        post = json.loads(path.read_text(encoding="utf-8"))
        post["threads"]["en"]["comments"][0]["body"] = body
        _write(path, post)
        return self.section(self.build(), "community")["thread"]["top_comment"]["body"]

    def test_a_comment_within_the_limit_comes_through_whole(self) -> None:
        body = "Saving you a click: the check is boring. " + "x" * 230 + " done."
        self.assertLessEqual(len(body), 280)
        self.assertEqual(self.body_of(body), body)

    def test_a_long_comment_ends_at_its_last_sentence_within_the_limit(self) -> None:
        first, second = "First sentence here. " + "a" * 150 + " ends.", "Second one is long " + "b" * 200 + "."
        self.assertEqual(self.body_of(f"{first} {second}"), first)

    def test_a_long_comment_with_no_sentence_end_is_cut_at_a_word(self) -> None:
        body = self.body_of("Top comment " + "words " * 60)
        self.assertLessEqual(len(body), 280)
        self.assertTrue(body.endswith("words…"), body[-20:])


class SeedTest(FixtureTestCase):
    def test_the_seed_lists_every_section_and_item_in_the_pages_language(self) -> None:
        payload = self.build(KO)
        seed = home_sections.seed_block(payload, KO)
        self.assertTrue(seed.startswith(render_home.SECTIONS_SEED_START) and seed.endswith(render_home.SECTIONS_SEED_END))
        self.assertEqual(re.findall(r'data-section="([a-z]+)"', seed), ORDER)
        self.assertIn(f'<h2><a href="/storylines">{locales.ui(KO)["nav.storylines"]}</a></h2>', seed)
        self.assertIn('<a href="/ko/weekly/2026-W49">49주차</a>', seed)
        self.assertIn('<a href="/ko/storyline/beta" lang="en">Beta</a>', seed)
        self.assertIn('<a href="/models/qwen">Qwen</a>', seed)
        self.assertNotIn('lang="en"', home_sections.seed_block(self.build(), DEFAULT))


def _day(month: int, day: int) -> date:
    return date(2026, month, day)


class LessonLedgerTest(unittest.TestCase):
    """What a day shows (``next_pick``), the record of it (``record``) and the days the payload holds (``lesson_days``)."""

    OLD = [("a", "2026-11-24"), ("b", "2026-11-24"), ("c", "2026-11-24")]
    NEW = [("n0", "2026-12-04"), ("n1", "2026-12-04")]

    def test_an_open_day_shows_the_newest_item_never_shown_then_the_one_shown_longest_ago(self) -> None:
        pool = self.NEW + self.OLD
        self.assertIsNone(home_sections.next_pick(pool, {}, "2026-11-01"), "before every item's own day")
        self.assertEqual(home_sections.next_pick(pool, {}, "2026-11-30"), "a", "the Dec 4 cards are not out yet")
        self.assertEqual(home_sections.next_pick(pool, {"a": "2026-11-30"}, "2026-12-04"), "n0")
        self.assertEqual(home_sections.next_pick(pool, {"a": "2026-11-30", "n0": "2026-12-04"}, "2026-12-05"), "n1", "an edition's cards in their order")
        shown = {"b": "2026-12-01", "c": "2026-12-02", "a": "2026-12-03", "n0": "2026-12-04", "n1": "2026-12-05"}
        self.assertEqual(home_sections.next_pick(pool, shown, "2026-12-06"), "b")

    def test_the_record_runs_through_tomorrow_and_a_second_run_changes_nothing(self) -> None:
        shown = home_sections.record({}, self.OLD, _day(12, 1))
        self.assertEqual(shown, {"2026-12-01": ["a"], "2026-12-02": ["b"]})
        self.assertEqual(home_sections.record(shown, self.OLD, _day(12, 1)), shown)
        self.assertEqual(home_sections.record(shown, self.OLD, _day(12, 2))["2026-12-03"], ["c"])

    def test_days_the_run_missed_are_filled_in_order(self) -> None:
        shown = home_sections.record({"2026-12-01": ["a"]}, self.OLD, _day(12, 5))
        self.assertEqual(shown, {"2026-12-01": ["a"], "2026-12-02": ["b"], "2026-12-03": ["c"],
                                 "2026-12-04": ["a"], "2026-12-05": ["b"], "2026-12-06": ["c"]})

    def test_a_new_item_takes_today_from_a_replay_and_the_replaced_pick_stays_shown(self) -> None:
        shown: dict[str, list[str]] = {}
        for today in (_day(12, 1), _day(12, 2), _day(12, 3), _day(12, 4)):
            shown = home_sections.record(shown, self.OLD, today)
        self.assertEqual((shown["2026-12-04"], shown["2026-12-05"]), (["a"], ["b"]), "replays, before the edition lands")

        # The Dec 4 edition lands after that morning's run.
        shown = home_sections.record(shown, self.NEW + self.OLD, _day(12, 4))
        self.assertEqual((shown["2026-12-04"], shown["2026-12-05"]), (["a", "n0"], ["b", "n1"]))
        shown = home_sections.record(shown, self.NEW + self.OLD, _day(12, 5))
        self.assertEqual(shown["2026-12-06"], ["c"], "a and b were met on Dec 4 and 5, so c has waited longest")

    def test_a_new_item_leaves_a_pick_of_its_own_edition_or_a_newer_one_alone(self) -> None:
        pool = [("n0", "2026-12-04"), ("n1", "2026-12-04"), ("n2", "2026-12-04"), ("late", "2026-11-30")] + self.OLD
        shown = {"2026-12-03": ["a"], "2026-12-04": ["n0"], "2026-12-05": ["n1"]}
        self.assertEqual(home_sections.record(shown, pool, _day(12, 4)), shown)

    def test_the_record_keeps_half_a_year(self) -> None:
        shown = home_sections.record({"2026-05-01": ["a"], "2026-11-30": ["b"]}, self.OLD, _day(12, 1))
        self.assertEqual(list(shown), ["2026-11-30", "2026-12-01", "2026-12-02"])

    def test_the_payload_days_are_the_record_from_yesterday_then_the_plan(self) -> None:
        pool = self.NEW + self.OLD
        shown = {"2026-12-02": ["b"], "2026-12-03": ["c"], "2026-12-04": ["a", "n0"], "2026-12-05": ["b", "n1"]}
        days = home_sections.lesson_days(shown, pool, {ident for ident, _ in pool}, 6)
        self.assertEqual(days, [
            ("2026-12-03", "c"), ("2026-12-04", "n0"), ("2026-12-05", "n1"),  # on record: the last pick of each day
            ("2026-12-06", "c"), ("2026-12-07", "a"), ("2026-12-08", "n0"),   # planned: shown longest ago first
        ])
        # A pick that can no longer be drawn gives the day back to the one it replaced.
        self.assertEqual(home_sections.lesson_days(shown, pool, {"a", "b", "c", "n1"}, 2)[1], ("2026-12-04", "a"))

    def test_with_nothing_on_record_the_days_start_before_the_newest_item(self) -> None:
        pool = self.NEW + self.OLD
        days = home_sections.lesson_days({}, pool, {ident for ident, _ in pool}, 4)
        self.assertEqual(days, [("2026-12-03", "a"), ("2026-12-04", "n0"), ("2026-12-05", "n1"), ("2026-12-06", "b")])
        self.assertEqual(home_sections.lesson_days({}, [], set(), 4), [])

    def test_no_reader_meets_an_item_twice_in_two_weeks_while_the_catalogue_moves_under_the_record(self) -> None:
        # Four months, hour by hour. Editions of six cards land on Tuesdays at 10:05 UTC
        # (two weeks skipped, two weeks with a Friday edition too). On Thursdays at 18:15
        # three concepts are updated and, every other week, a new one appears. The hourly
        # run records at :26. Readers in Honolulu, UTC and Seoul look at 07:00, 13:00 and
        # 22:00 local time, and right after each landing, before the run has recorded it.
        start = datetime(2026, 9, 1)
        cards = [(f"e{n}-{place}", (start.date() - timedelta(weeks=5 - n)).isoformat()) for n in range(5) for place in range(6)][::-1]
        concepts = {f"k{n}": (start.date() - timedelta(days=3 * n + 1)).isoformat() for n in range(20)}
        met: dict[tuple[int, str], dict[str, set[str]]] = {}
        updates = 0

        def pools() -> dict[str, list[tuple[str, str]]]:
            return {"techniques": cards[:24], "concepts": sorted(concepts.items(), key=lambda item: (item[1], item[0]), reverse=True)}

        # The record exists before the first reader does: the change that ships the lesson ships its first days.
        ledger = {kind: home_sections.record({}, pool, start.date() - timedelta(days=1)) for kind, pool in pools().items()}

        def look(now: datetime) -> None:
            for offset in (-10, 0, 9):
                local = now + timedelta(hours=offset)
                if (local.hour, local.minute) not in ((7, 0), (13, 0), (22, 0)) and now.minute == 0:
                    continue
                for kind, pool in pools().items():
                    days = dict(home_sections.lesson_days(ledger[kind], pool, {ident for ident, _ in pool} | {i for ids in ledger[kind].values() for i in ids}, 28))
                    met.setdefault((offset, kind), {}).setdefault(local.date().isoformat(), set()).add(days[local.date().isoformat()])

        for hour in range(24 * 120):
            now = start + timedelta(hours=hour)
            week = (now.date() - start.date()).days // 7
            look(now)
            if now.hour == 10 and week not in (5, 9) and (now.weekday() == 1 or (now.weekday() == 4 and week in (12, 13))):
                cards[:0] = [(f"t{now:%m%d}-{place}", now.date().isoformat()) for place in range(6)]
                look(now + timedelta(minutes=10))
            if now.hour == 18 and now.weekday() == 3:
                for slug in sorted(concepts)[updates % 17: updates % 17 + 3]:
                    concepts[slug] = now.date().isoformat()
                if week % 2:
                    concepts[f"new{week}"] = now.date().isoformat()
                updates += 3
                look(now + timedelta(minutes=20))
            ledger = {kind: home_sections.record(ledger[kind], pool, now.date()) for kind, pool in pools().items()}

        self.assertEqual(len(met), 6)
        for (offset, kind), by_day in met.items():
            last: dict[str, str] = {}
            for day in sorted(by_day):
                for ident in sorted(by_day[day]):
                    if ident in last:
                        gap = (date.fromisoformat(day) - date.fromisoformat(last[ident])).days
                        self.assertGreater(gap, 14, f"UTC{offset:+d} {kind}: {ident} on {last[ident]} and again on {day}")
                    last[ident] = day
            self.assertGreater(len(by_day), 110, f"UTC{offset:+d} {kind}: a pick on every day")


class LessonTest(FixtureTestCase):
    def build(self, locale: str = DEFAULT, **cfg) -> dict:
        return home_sections.build(locale, self.data, self.web, lesson_config={"days": 28, "max_effort": "medium", "techniques": 24, "concepts": 60, **cfg})

    def test_techniques_are_the_card_of_each_day(self) -> None:
        techniques = self.build()["lesson"]["techniques"]
        # The withdrawn Nov 28 edition and the empty Dec 8 one publish nothing; a card with no id or an empty field never shows.
        self.assertEqual([t["id"] for t in techniques[:8]], ["old-0", "card-0", "card-1", "card-2", "card-3", "card-4", "old-1", "old-0"])
        self.assertEqual([t["day"] for t in techniques], [(date(2026, 11, 30) + timedelta(days=n)).isoformat() for n in range(28)])
        self.assertEqual(techniques[0], {
            "id": "old-0", "href": "/playbook/2026-11-24", "day": "2026-11-30", "title": "Old `tool` card",
            "area": "Evals", "effort": "medium", "problem": "Old P.", "apply": "Old A.", "result": "Old R.",
        })
        self.assertEqual((techniques[6]["area"], techniques[6]["effort"]), ("", ""), "a card without tags still teaches")
        self.assertEqual([t["id"] for t in self.build(days=3)["lesson"]["techniques"]], ["old-0", "card-0", "card-1"])

    def test_a_card_heavier_than_the_effort_cap_never_shows(self) -> None:
        path = self.data / "playbook/2026-12-01.json"
        edition = json.loads(path.read_text(encoding="utf-8"))
        edition["cards"][1]["effort"] = "high"
        edition["cards"][2]["effort"] = "medium"
        _write(path, edition)

        def ids(**cfg) -> list[str]:
            return sorted({t["id"] for t in self.build(**cfg)["lesson"]["techniques"]})

        self.assertEqual(ids(), ["card-0", "card-2", "card-3", "card-4", "old-0", "old-1"])
        self.assertEqual(ids(max_effort="low"), ["card-0", "card-3", "card-4", "old-1"])
        self.assertEqual(ids(max_effort="high"), ["card-0", "card-1", "card-2", "card-3", "card-4", "old-0", "old-1"])

    def test_concepts_are_the_concept_of_each_day(self) -> None:
        concepts = self.build()["lesson"]["concepts"]
        # With nothing on record: the newest concept out by Dec 3, the one updated Dec 4 on its day, then the rest.
        self.assertEqual([c["id"].split(":")[1] for c in concepts[:5]], ["evals", "context", "sandbox", "older", "evals"])
        self.assertEqual(concepts[1], {
            "id": "foundations:context", "href": "/foundations/context", "question": "Why context?",
            "summary": "Context is a lifecycle, not a buffer: see the guide and web_fetch.", "day": "2026-12-04",
        })
        self.assertEqual(len(self.build(days=2)["lesson"]["concepts"]), 2)

    def test_an_edition_is_translated_only_when_every_card_is(self) -> None:
        techniques = {t["id"]: t for t in self.build(KO)["lesson"]["techniques"]}
        self.assertEqual((techniques["card-1"]["title"], techniques["card-1"]["apply"]), ("카드 1", "적용."))
        self.assertNotIn("lang", techniques["card-1"])
        self.assertEqual(techniques["card-1"]["localized_href"], "/ko/playbook/2026-12-01")
        old = techniques["old-0"]  # no Korean for Nov 24
        self.assertEqual((old["title"], old["lang"], old["localized_href"]), ("Old `tool` card", "en", "/ko/playbook/2026-11-24"))

        # One Dec 1 card missing its Korean apply puts the whole edition back in English.
        path = self.data / f"i18n/{KO}/playbook/2026-12-01.json"
        artifact = json.loads(path.read_text(encoding="utf-8"))
        artifact["cards"][4]["apply"] = ""
        _write(path, artifact)
        dec1 = {t["id"]: t for t in self.build(KO)["lesson"]["techniques"] if t["href"] == "/playbook/2026-12-01"}
        self.assertEqual({(t["title"], t.get("lang")) for t in dec1.values()}, {(f"Card {n}", "en") for n in range(5)})

    def test_concepts_follow_their_own_translation(self) -> None:
        concepts = {c["id"]: c for c in self.build(KO)["lesson"]["concepts"]}
        context = concepts["foundations:context"]
        self.assertEqual((context["question"], context["summary"]), ("왜 컨텍스트?", "한 줄 답."))
        self.assertNotIn("lang", context)
        self.assertEqual(concepts["foundations:evals"]["lang"], "en")

    def test_a_question_that_is_not_the_title_has_no_translation(self) -> None:
        # A translation carries the title; a question worded differently was never translated.
        path = self.data / "foundations/index.json"
        index = json.loads(path.read_text(encoding="utf-8"))
        index["concepts"]["context"]["question"] = "Why does context need a lifecycle?"
        _write(path, index)
        _write(self.data / f"i18n/{KO}/foundations/context.json", {
            "locale": KO, "source_hash": render.i18n_source_hash(index["concepts"]["context"]),
            "title": "왜 컨텍스트?", "question": "Why does context need a lifecycle?", "summary": "한 줄 답.",
        })
        concept = next(c for c in self.build(KO)["lesson"]["concepts"] if c["id"] == "foundations:context")
        self.assertEqual((concept["question"], concept["lang"]), ("Why does context need a lifecycle?", "en"))
        self.assertEqual(self.section(self.build(KO), "foundations")["items"][0]["lang"], "en")

    def test_an_empty_list_is_left_out_and_so_is_an_empty_lesson(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        self.assertNotIn("lesson", home_sections.build(DEFAULT, empty, self.web))
        (self.data / "playbook/index.json").unlink()
        self.assertEqual(list(self.build()["lesson"]), ["concepts"])

    def test_the_sections_are_unchanged_by_the_lesson(self) -> None:
        payload = self.build(KO)
        self.assertEqual(list(payload), ["version", "locale", "sections", "lesson"])
        self.assertEqual(self.section(payload, "playbook")["edition"], {
            "id": "playbook:2026-12-01", "href": "/playbook/2026-12-01", "localized_href": "/ko/playbook/2026-12-01",
            "title": "플레이북", "date": "2026-12-01", "card_count": 5,
            "cards": [{"title": f"카드 {n}", "area": "Safety", "problem": "문제.", "apply": "적용.", "result": "결과.", "effort": "low"} for n in range(3)],
        })
        self.assertEqual(self.section(payload, "foundations")["items"][:2], [
            {"id": "foundations:context", "href": "/foundations/context", "question": "왜 컨텍스트?", "summary": "한 줄 답.", "updated": "2026-12-04"},
            {"id": "foundations:evals", "href": "/foundations/evals", "question": "Why evals?",
             "summary": _concept("x", "2026-01-01")["summary"].strip(), "updated": "2026-12-02", "lang": "en"},
        ])

    def test_the_recorded_days_are_what_the_payload_shows(self) -> None:
        _write(self.data / "lesson/shown.json", {
            "techniques": {"2026-12-06": ["card-3"], "2026-12-07": ["old-0", "card-4"], "2026-12-08": ["gone", "old-1"]},
            "concepts": {"2026-12-07": ["foundations:older"], "2026-12-08": ["foundations:sandbox"]},
        })
        lesson = self.build()["lesson"]
        self.assertEqual([(t["day"], t["id"]) for t in lesson["techniques"][:5]], [
            ("2026-12-06", "card-3"), ("2026-12-07", "card-4"), ("2026-12-08", "old-1"),
            ("2026-12-09", "card-0"), ("2026-12-10", "card-1"),  # planned: the cards never shown, newest first
        ])
        self.assertEqual([(c["day"], c["id"]) for c in lesson["concepts"][:3]], [
            ("2026-12-06", "foundations:context"), ("2026-12-07", "foundations:older"), ("2026-12-08", "foundations:sandbox"),
        ])
        self.assertEqual(len(lesson["techniques"]), 28)

    def test_the_hourly_record_writes_today_and_tomorrow_once(self) -> None:
        cfg = {"days": 28, "max_effort": "medium", "techniques": 24, "concepts": 60}
        ledger = home_sections.record_lesson(self.data, _day(12, 7), cfg)
        self.assertEqual(ledger["techniques"], {"2026-12-07": ["card-0"], "2026-12-08": ["card-1"]})
        self.assertEqual(ledger["concepts"], {"2026-12-07": ["foundations:context"], "2026-12-08": ["foundations:evals"]})
        path = self.data / "lesson/shown.json"
        written = path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(written), ledger)
        home_sections.record_lesson(self.data, _day(12, 7), cfg)
        self.assertEqual(path.read_text(encoding="utf-8"), written)
        self.assertEqual(self.build()["lesson"]["techniques"][1]["id"], "card-0", "the payload's second day is the record's today")

    def test_the_seed_carries_todays_technique_and_concept_whole_before_the_sections(self) -> None:
        payload = self.build(KO)
        seed = home_sections.seed_block(payload, KO)
        ui = locales.ui(KO)
        self.assertLess(seed.index('data-lesson="technique"'), seed.index('data-lesson="concept"'))
        self.assertLess(seed.index('data-lesson="concept"'), seed.index("data-section="))
        self.assertIn(f'<h2>{ui["lesson.try"]}</h2><h3><a href="/ko/playbook/2026-12-01">카드 0</a></h3>', seed)
        self.assertIn(f'<dt>{ui["sections.apply"]}</dt><dd>적용.</dd>', seed)
        self.assertIn(f'<h2>{ui["lesson.concept"]}</h2><h3><a href="/foundations/context">왜 컨텍스트?</a></h3><p>한 줄 답.</p>', seed)

        english = self.build("ru")
        self.assertEqual(english["lesson"]["techniques"][1]["id"], "card-0")
        english["lesson"]["techniques"][1]["problem"] = "Use <b> & {braces}."
        seed = home_sections.seed_block(english, "ru")
        self.assertIn('<a href="/playbook/2026-12-01" lang="en">Card 0</a>', seed)
        self.assertIn('<dd lang="en">Use &lt;b&gt; &amp; {braces}.</dd>', seed)
        self.assertNotIn("home-lesson", home_sections.seed_block({**payload, "lesson": {}}, KO))


class CommittedPagesTest(unittest.TestCase):
    def test_every_home_page_carries_the_sections_copy_of_its_json(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                payload = json.loads(home_sections.output_path(code).read_text(encoding="utf-8"))
                self.assertEqual(payload["locale"], code)
                self.assertTrue(payload["sections"])
                html = render_home.output_path(code).read_text(encoding="utf-8")
                self.assertEqual(render_home.seed_region(html, "sections"), home_sections.seed_block(payload, code))

    def test_the_sections_follow_the_list_without_a_hidden_attribute(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code).read_text(encoding="utf-8")
                after_list = html.split('<section id="list"', 1)[1]
                self.assertLess(after_list.index('<section id="homeSections"'), after_list.index('id="readerTuningBanner"'))
                self.assertRegex(after_list, r'<section id="homeSections" class="home-sections" aria-labelledby="homeSectionsHead">')
                self.assertIn('id="homeSectionsHead"', after_list)

    def test_scripted_readers_never_see_the_crawler_copy(self) -> None:
        # The head marks a scripted document before the body is parsed and one rule hides the copy there,
        # so it never paints and never shifts layout for them; crawlers and no-JS readers keep it.
        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code).read_text(encoding="utf-8")
                head = html.split("</head>", 1)[0]
                inline = [body for attrs, body in re.findall(r"<script([^>]*)>(.*?)</script>", head, re.S) if "src=" not in attrs]
                self.assertTrue(any("document.documentElement.setAttribute('data-scripted', '')" in body for body in inline))
                styles = "".join(re.findall(r"<style>(.*?)</style>", head, re.S))
                self.assertIn("html[data-scripted] .home-sections:not(.hs-live) { display: none; }", styles)
        # Only the drawn zone lifts the rule: web/home-sections.js sets hs-live in the step that replaces
        # the copy, and nothing else sets it, so a payload that fails to load leaves the copy hidden.
        module = (ROOT / "web" / "home-sections.js").read_text(encoding="utf-8")
        self.assertIn("zone.innerHTML = headHtml();\n      zone.classList.add('hs-live');", module)
        setters = sorted(p.name for p in (ROOT / "web").glob("*.js") if "hs-live" in p.read_text(encoding="utf-8"))
        self.assertEqual(setters, ["home-sections.js"])

    def test_every_tracked_id_in_the_committed_files_names_a_record_on_disk(self) -> None:
        records = {
            "storylines": lambda k: (ROOT / "data/storylines" / f"{k}.json").is_file(),
            "weekly": lambda k: (ROOT / "data/weekly" / f"{k}.json").is_file(),
            "playbook": lambda k: (ROOT / "data/playbook" / f"{k}.json").is_file(),
            "map": lambda k: k in json.loads((ROOT / "data/wiki/index.json").read_text(encoding="utf-8"))["nodes"],
            "foundations": lambda k: k in json.loads((ROOT / "data/foundations/index.json").read_text(encoding="utf-8"))["concepts"],
            "community": lambda k: (ROOT / "data/community" / f"{k.replace(':', '/')}.json").is_file(),
        }
        for code in locales.LOCALES:
            payload = json.loads(home_sections.output_path(code).read_text(encoding="utf-8"))
            for section in payload["sections"]:
                for ident in section["tracked"]:
                    with self.subTest(code=code, id=ident):
                        self.assertRegex(ident, rf"^{ID_FORMAT[section['id']]}$")
                        self.assertTrue(records[section["id"]](ident.split(":", 1)[1]))


if __name__ == "__main__":
    unittest.main()
