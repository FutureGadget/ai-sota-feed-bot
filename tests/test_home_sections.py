"""The home page's row of problems and its lesson (pipeline/home_sections.py).

Fixture tests build a small data and web tree in a temp dir, so they never read
or write the real one. The committed-page tests check that every home page
carries the row and the lesson of its language's committed JSON.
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

import build_wiki  # noqa: E402
import home_sections  # noqa: E402
import locales  # noqa: E402
import render_home  # noqa: E402
import render_static_pages as render  # noqa: E402
import topic_links  # noqa: E402

DEFAULT = locales.DEFAULT
KO = "ko"


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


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
    cards = [{"id": f"card-{n}", "title": f"Card {n}", "topic_url": "/topic/agent-cost", "area": "Safety", "problem": "P.", "apply": "A.", "result": "R.", "effort": "low"} for n in range(5)]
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

    # Korean: a current Playbook edition and a current concept.
    def artifact(kind: str, ident: str, source: dict, **fields) -> None:
        _write(data / f"i18n/{KO}/{kind}/{ident}.json", {"locale": KO, "source_hash": render.i18n_source_hash(source), **fields})

    artifact("playbook", "2026-12-01", playbook, title="플레이북",
             cards=[{**c, "title": f"카드 {n}", "problem": "문제.", "apply": "적용.", "result": "결과."} for n, c in enumerate(cards)])
    artifact("foundations", "context", concepts["context"], title="왜 컨텍스트?", question=concepts["context"]["question"],
             summary="**한** 줄 답.")
    for page in ("topic/agent-cost", "playbook"):
        (web / KO / f"{page}.html").parent.mkdir(parents=True, exist_ok=True)
        (web / KO / f"{page}.html").write_text("<!doctype html>", encoding="utf-8")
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

class ProblemsTest(FixtureTestCase):
    def test_each_published_topic_gets_its_problem_with_a_count_of_its_techniques(self) -> None:
        # agent-memory and agent-latency are published with no card; the other topics are missing or drafts.
        self.assertEqual(self.build()["problems"], [
            {"id": "memory", "href": "/topic/agent-memory", "title": locales.ui(DEFAULT)["problems.memory"], "techniques": 0},
            {"id": "cost", "href": "/topic/agent-cost", "title": locales.ui(DEFAULT)["problems.cost"], "techniques": 5},
            {"id": "latency", "href": "/topic/agent-latency", "title": locales.ui(DEFAULT)["problems.latency"], "techniques": 0},
        ])

    def test_a_card_a_routine_adds_counts_on_the_next_build(self) -> None:
        path = self.data / "playbook/2026-12-01.json"
        edition = json.loads(path.read_text(encoding="utf-8"))
        edition["cards"].append({**edition["cards"][0], "id": "added", "topic_url": "/topic/agent-memory"})
        _write(path, edition)
        self.assertEqual({p["id"]: p["techniques"] for p in self.build()["problems"]}, {"memory": 1, "cost": 5, "latency": 0})

    def test_a_missing_wiki_leaves_the_row_out_and_never_fails_the_render(self) -> None:
        (self.data / "wiki/index.json").unlink()
        payload = self.build()
        self.assertEqual(payload["problems"], [])
        self.assertNotIn("home-problems", home_sections.seed_block(payload, DEFAULT))
        self.assertEqual(len(home_sections.missing_problems(self.data)), len(home_sections.PROBLEMS))

    def test_the_row_is_in_the_pages_language_and_links_localized_pages_that_exist(self) -> None:
        seed = home_sections.seed_block(self.build(KO), KO)
        self.assertTrue(seed.startswith(render_home.SECTIONS_SEED_START) and seed.endswith(render_home.SECTIONS_SEED_END))
        self.assertIn(f'<h2 id="homeProblemsHead">{locales.ui(KO)["problems.title"]}</h2>', seed)
        self.assertIn(f'<a href="/ko/topic/agent-cost" data-problem="cost" data-problem-pos="2"><span class="hp-t">{locales.ui(KO)["problems.cost"]}</span>', seed)
        self.assertIn('<a href="/topic/agent-memory" data-problem="memory"', seed)
        self.assertEqual(seed.count('class="hp-n"'), 1, "a topic with no technique shows no count")
        self.assertIn('data-problem="all" data-problem-pos="4"', seed)

    def test_an_unchanged_tree_writes_the_same_bytes(self) -> None:
        self.assertEqual(home_sections.dumps(self.build(KO)), home_sections.dumps(self.build(KO)))


class ProblemTableTest(unittest.TestCase):
    """What keeps the row whole as the routines change the wiki: a new area needs a problem, a lead topic must stay."""

    def test_every_know_how_area_has_one_problem_in_map_order(self) -> None:
        self.assertEqual([p.area for p in home_sections.PROBLEMS], [area for area, _ in build_wiki.AREAS])

    def test_every_problem_opens_a_published_topic_with_techniques(self) -> None:
        self.assertEqual(home_sections.missing_problems(ROOT / "data"), [])
        counts = topic_links.technique_counts(ROOT / "data")
        for problem in home_sections.PROBLEMS:
            with self.subTest(problem=problem.area):
                self.assertGreater(counts[problem.topic], 0)


def _day(month: int, day: int) -> date:
    return date(2026, month, day)


class LessonLedgerTest(unittest.TestCase):
    """What a day shows (``next_pick``), the record of it (``record``) and the days the payload holds (``lesson_days``)."""

    OLD = [("a", "2026-11-24"), ("b", "2026-11-24"), ("c", "2026-11-24")]
    NEW = [("n0", "2026-12-04"), ("n1", "2026-12-04")]
    EMPTY = home_sections.Ledger({}, ())

    @staticmethod
    def record(ledger: home_sections.Ledger, pool: list[tuple[str, str]], today: date, gone: tuple[str, ...] = ()) -> home_sections.Ledger:
        return home_sections.record(ledger, [item for item in pool if item[0] not in gone], {ident for ident, _ in pool} - set(gone), today)

    @staticmethod
    def days(ledger: home_sections.Ledger, pool: list[tuple[str, str]], length: int, gone: tuple[str, ...] = ()) -> list[tuple[str, str]]:
        return home_sections.lesson_days(ledger, pool, {ident for ident, _ in pool} - set(gone), length)

    def daily(self, pool: list[tuple[str, str]], *todays: date, ledger: home_sections.Ledger = EMPTY) -> home_sections.Ledger:
        for today in todays:
            ledger = self.record(ledger, pool, today)
        return ledger

    def test_an_open_day_shows_the_newest_item_never_shown_then_the_one_shown_longest_ago(self) -> None:
        pool = self.NEW + self.OLD
        self.assertIsNone(home_sections.next_pick(pool, {}, "2026-11-01"), "before every item's own day")
        self.assertEqual(home_sections.next_pick(pool, {}, "2026-11-30"), "a", "the Dec 4 cards are not out yet")
        self.assertEqual(home_sections.next_pick(pool, {"a": "2026-11-30"}, "2026-12-04"), "n0")
        self.assertEqual(home_sections.next_pick(pool, {"a": "2026-11-30", "n0": "2026-12-04"}, "2026-12-05"), "n1", "an edition's cards in their order")
        shown = {"b": "2026-12-01", "c": "2026-12-02", "a": "2026-12-03", "n0": "2026-12-04", "n1": "2026-12-05"}
        self.assertEqual(home_sections.next_pick(pool, shown, "2026-12-06"), "b")

    def test_the_first_run_records_yesterday_today_and_tomorrow_and_a_second_run_changes_nothing(self) -> None:
        ledger = self.record(self.EMPTY, self.OLD, _day(12, 1))
        self.assertEqual(ledger.shown, {"2026-11-30": ["a"], "2026-12-01": ["b"], "2026-12-02": ["c"]})
        self.assertEqual(ledger.known, tuple(self.OLD))
        self.assertEqual(self.record(ledger, self.OLD, _day(12, 1)), ledger)
        self.assertEqual(self.record(ledger, self.OLD, _day(12, 2)).shown["2026-12-03"], ["a"])
        self.assertEqual(self.record(ledger, self.OLD, _day(11, 20)).shown, ledger.shown, "a clock that went back adds no day")

    def test_days_the_run_missed_are_filled_in_order(self) -> None:
        ledger = self.record(home_sections.Ledger({"2026-12-01": ["a"]}, tuple(self.OLD)), self.OLD, _day(12, 5))
        self.assertEqual(ledger.shown, {"2026-12-01": ["a"], "2026-12-02": ["b"], "2026-12-03": ["c"],
                                        "2026-12-04": ["a"], "2026-12-05": ["b"], "2026-12-06": ["c"]})

    def test_a_day_on_record_never_changes_and_a_new_item_shows_from_the_first_open_day(self) -> None:
        ledger = self.daily(self.OLD, _day(12, 1), _day(12, 2), _day(12, 3), _day(12, 4))
        before = dict(ledger.shown)
        self.assertEqual((before["2026-12-04"], before["2026-12-05"]), (["b"], ["c"]))

        # The Dec 4 edition lands after that morning's run. The next run only takes note of it.
        landed = self.NEW + self.OLD
        ledger = self.record(ledger, landed, _day(12, 4))
        self.assertEqual(ledger.shown, before)
        self.assertEqual(ledger.known, tuple(landed))
        ledger = self.daily(landed, _day(12, 5), _day(12, 6), _day(12, 7), ledger=ledger)
        self.assertEqual({day: ledger.shown[day] for day in ("2026-12-06", "2026-12-07", "2026-12-08")},
                         {"2026-12-06": ["n0"], "2026-12-07": ["n1"], "2026-12-08": ["a"]})
        self.assertEqual({day: picks for day, picks in ledger.shown.items() if day in before}, before)

    def test_the_planned_days_are_the_days_the_next_runs_record_whatever_lands_or_moves_meanwhile(self) -> None:
        ledger = self.daily(self.OLD, _day(12, 1), _day(12, 2), _day(12, 3))
        planned = self.days(ledger, self.OLD, 9)
        self.assertEqual(planned[:3], [("2026-12-02", "c"), ("2026-12-03", "a"), ("2026-12-04", "b")], "on record, from yesterday")
        # An edition lands and a known item is re-dated before any run sees either.
        moved = self.NEW + [("a", "2026-12-06"), ("c", "2026-11-24"), ("b", "2026-11-24")]
        self.assertEqual(self.days(ledger, moved, 9), planned)
        # No run for two days, then one: it records what the payload planned for the days it missed.
        late = self.record(ledger, moved, _day(12, 6))
        self.assertEqual([(day, late.shown[day][-1]) for day in sorted(late.shown) if day >= "2026-12-02"], planned[:6])

    def test_a_pick_that_can_no_longer_be_drawn_gets_a_recorded_stand_in(self) -> None:
        pool = self.OLD + [("d", "2026-11-17"), ("e", "2026-11-17")]
        ledger = self.daily(pool, _day(12, 1), _day(12, 2))  # Nov 30 a, Dec 1 b, Dec 2 c, Dec 3 d
        # b's edition is withdrawn on Dec 2: the payload shows the stand-in at once, and the next run records it.
        self.assertEqual(self.days(ledger, pool, 4, gone=("b",))[:3], [("2026-12-01", "e"), ("2026-12-02", "c"), ("2026-12-03", "d")])
        repaired = self.record(ledger, pool, _day(12, 2), gone=("b",))
        self.assertEqual(repaired.shown["2026-12-01"], ["b", "e"])
        self.assertEqual(self.days(repaired, pool, 5, gone=("b",))[3:], [("2026-12-04", "a"), ("2026-12-05", "e")], "the stand-in has had its turn")

    def test_the_record_keeps_half_a_year(self) -> None:
        ledger = self.record(home_sections.Ledger({"2026-05-01": ["a"], "2026-11-30": ["b"]}, tuple(self.OLD)), self.OLD, _day(12, 1))
        self.assertEqual(list(ledger.shown), ["2026-11-30", "2026-12-01", "2026-12-02"])

    def test_with_nothing_on_record_the_days_start_before_the_newest_item(self) -> None:
        pool = self.NEW + self.OLD
        self.assertEqual(self.days(self.EMPTY, pool, 4), [("2026-12-03", "a"), ("2026-12-04", "n0"), ("2026-12-05", "n1"), ("2026-12-06", "b")])
        self.assertEqual(self.days(self.EMPTY, [], 4), [])

    def test_a_stored_record_of_any_other_shape_is_refused(self) -> None:
        good = {"techniques": {"shown": {"2026-12-01": ["a"]}, "known": [["a", "2026-11-24"]]}, "concepts": {"shown": {}, "known": []}}
        self.assertEqual(home_sections.parse_ledger(good)["techniques"], home_sections.Ledger({"2026-12-01": ["a"]}, (("a", "2026-11-24"),)))
        self.assertEqual(home_sections.parse_ledger({})["concepts"], self.EMPTY)
        for bad in (None, [], {"techniques": []}, {"techniques": {"shown": {"2026-12-01": "abc"}, "known": []}},
                    {"techniques": {"shown": {"Dec 1": ["a"]}, "known": []}}, {"techniques": {"shown": {"2026-12-01": []}, "known": []}},
                    {"techniques": {"shown": {}, "known": ["a"]}}, {"techniques": {"shown": {}}}):
            with self.subTest(bad=bad), self.assertRaises(home_sections.LedgerError):
                home_sections.parse_ledger(bad)

    def test_no_reader_meets_an_item_twice_in_two_weeks_while_the_catalogue_moves_under_the_record(self) -> None:
        # Four months, hour by hour. Editions of six cards land on Tuesdays at 10:05 UTC
        # (two weeks skipped, two weeks with a Friday edition too, one edition withdrawn a
        # day later). On Thursdays at 18:15 three concepts are updated and, every other
        # week, a new one appears. The hourly run records at :26, but four hours in ten it
        # does not run, and every ninth day it does not run at all. Readers from Honolulu
        # to Kiritimati look at 07:00, 13:00 and 22:00 local time, and right after each
        # landing, before any run has seen it.
        start = datetime(2026, 9, 1)
        cards = [(f"e{n}-{place}", (start.date() - timedelta(weeks=5 - n)).isoformat()) for n in range(5) for place in range(6)][::-1]
        concepts = {f"k{n:02d}": (start.date() - timedelta(days=3 * n + 1)).isoformat() for n in range(20)}
        met: dict[tuple[int, str], dict[str, set[str]]] = {}
        updates = 0

        def pools() -> dict[str, list[tuple[str, str]]]:
            return {"techniques": cards[:24], "concepts": sorted(concepts.items(), key=lambda item: (item[1], item[0]), reverse=True)}

        def drawable() -> dict[str, set[str]]:
            return {"techniques": {ident for ident, _ in cards}, "concepts": set(concepts)}

        def run(ledger: dict[str, home_sections.Ledger], today: date) -> dict[str, home_sections.Ledger]:
            return {kind: home_sections.record(ledger[kind], pool, drawable()[kind], today) for kind, pool in pools().items()}

        def look(now: datetime) -> None:
            for offset in (-10, -5, 0, 9, 14):
                local = now + timedelta(hours=offset)
                if now.minute == 0 and local.hour not in (7, 13, 22):
                    continue
                for kind, pool in pools().items():
                    days = dict(home_sections.lesson_days(ledger[kind], pool, drawable()[kind], 28))
                    met.setdefault((offset, kind), {}).setdefault(local.date().isoformat(), set()).add(days[local.date().isoformat()])

        # The record exists before the first reader does: the change that ships the lesson ships its first days.
        ledger = run({kind: home_sections.Ledger({}, ()) for kind in pools()}, start.date() - timedelta(days=1))
        withdrawn: set[str] = set()
        for hour in range(24 * 120):
            now = start + timedelta(hours=hour)
            day_number = (now.date() - start.date()).days
            week = day_number // 7
            look(now)
            if now.hour == 10 and week not in (5, 9) and (now.weekday() == 1 or (now.weekday() == 4 and week in (12, 13))):
                cards[:0] = [(f"t{now:%m%d}-{place}", now.date().isoformat()) for place in range(6)]
                look(now + timedelta(minutes=10))
            if now.hour == 9 and now.weekday() == 2 and week == 7:
                gone = {ident for ident, own in cards if own == (now.date() - timedelta(days=1)).isoformat()}
                withdrawn |= gone
                cards[:] = [card for card in cards if card[0] not in gone]
                look(now + timedelta(minutes=10))
            if now.hour == 18 and now.weekday() == 3:
                for slug in sorted(concepts)[updates % 17: updates % 17 + 3]:
                    concepts[slug] = now.date().isoformat()
                if week % 2:
                    concepts[f"new{week:02d}"] = now.date().isoformat()
                updates += 3
                look(now + timedelta(minutes=20))
            if day_number % 9 != 8 and (hour * 7) % 10 >= 4:
                ledger = run(ledger, now.date())

        self.assertEqual(len(met), 10)
        self.assertTrue(withdrawn)
        for (offset, kind), by_day in met.items():
            last: dict[str, str] = {}
            for day in sorted(by_day):
                picks = by_day[day] - withdrawn
                self.assertLessEqual(len(picks), 1, f"UTC{offset:+d} {kind}: {day} showed {sorted(by_day[day])}")
                for ident in picks:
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

    def test_a_question_that_is_not_the_title_follows_its_own_translation(self) -> None:
        # An artifact from before `question` was translated holds it in English.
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

        _write(self.data / f"i18n/{KO}/foundations/context.json", {
            "locale": KO, "source_hash": render.i18n_source_hash(index["concepts"]["context"]),
            "title": "왜 컨텍스트?", "question": "컨텍스트에 왜 수명 주기가 필요한가?", "summary": "한 줄 답.",
        })
        concept = next(c for c in self.build(KO)["lesson"]["concepts"] if c["id"] == "foundations:context")
        self.assertEqual(concept["question"], "컨텍스트에 왜 수명 주기가 필요한가?")
        self.assertNotIn("lang", concept)

    def test_an_empty_list_is_left_out_and_so_is_an_empty_lesson(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        self.assertNotIn("lesson", home_sections.build(DEFAULT, empty, self.web))
        (self.data / "playbook/index.json").unlink()
        self.assertEqual(list(self.build()["lesson"]), ["concepts"])

    CFG = {"days": 28, "max_effort": "medium", "techniques": 24, "concepts": 60}

    def test_the_recorded_days_are_what_the_payload_shows(self) -> None:
        known = [[f"card-{n}", "2026-12-01"] for n in range(5)] + [["old-0", "2026-11-24"], ["old-1", "2026-11-24"]]
        _write(self.data / "lesson/shown.json", {
            "techniques": {"shown": {"2026-12-06": ["card-3"], "2026-12-07": ["card-4"], "2026-12-08": ["gone", "old-1"]}, "known": known},
            "concepts": {"shown": {"2026-12-07": ["foundations:older"], "2026-12-08": ["foundations:sandbox"]},
                         "known": [["foundations:context", "2026-12-04"], ["foundations:evals", "2026-12-02"]]},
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

    def test_the_hourly_record_writes_yesterday_today_and_tomorrow_once(self) -> None:
        ledger = home_sections.record_lesson(self.data, _day(12, 7), self.CFG)
        self.assertEqual(ledger["techniques"].shown, {"2026-12-06": ["card-0"], "2026-12-07": ["card-1"], "2026-12-08": ["card-2"]})
        self.assertEqual(ledger["concepts"].shown, {"2026-12-06": ["foundations:context"], "2026-12-07": ["foundations:evals"], "2026-12-08": ["foundations:sandbox"]})
        path = self.data / "lesson/shown.json"
        written = path.read_text(encoding="utf-8")
        self.assertEqual(home_sections.parse_ledger(json.loads(written)), ledger)
        home_sections.record_lesson(self.data, _day(12, 7), self.CFG)
        self.assertEqual(path.read_text(encoding="utf-8"), written)
        self.assertEqual([t["id"] for t in self.build()["lesson"]["techniques"][:4]], ["card-0", "card-1", "card-2", "card-3"])

    def test_a_record_that_cannot_be_read_is_left_alone(self) -> None:
        path = self.data / "lesson/shown.json"
        for damaged in ('{"techniques": {"shown": {"2026-12-0', '{"techniques": {"2026-12-06": ["card-0"]}}'):
            with self.subTest(damaged=damaged):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(damaged, encoding="utf-8")
                with self.assertRaises(home_sections.LedgerError):
                    home_sections.record_lesson(self.data, _day(12, 7), self.CFG)
                self.assertEqual(path.read_text(encoding="utf-8"), damaged)
                # The page still gets a lesson: the days are planned as with nothing on record.
                self.assertEqual(self.build()["lesson"]["techniques"][1]["id"], "card-0")

    def test_the_seed_carries_todays_technique_and_concept_whole_before_the_row(self) -> None:
        payload = self.build(KO)
        seed = home_sections.seed_block(payload, KO)
        ui = locales.ui(KO)
        self.assertLess(seed.index('data-lesson="technique"'), seed.index('data-lesson="concept"'))
        self.assertLess(seed.index('data-lesson="concept"'), seed.index("home-problems"))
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
    def test_every_home_page_carries_the_row_and_lesson_of_its_json(self) -> None:
        for code in locales.LOCALES:
            with self.subTest(code=code):
                payload = json.loads(home_sections.output_path(code).read_text(encoding="utf-8"))
                self.assertEqual(payload["locale"], code)
                self.assertEqual(len(payload["problems"]), len(home_sections.PROBLEMS))
                html = render_home.output_path(code).read_text(encoding="utf-8")
                self.assertEqual(render_home.seed_region(html, "sections"), home_sections.seed_block(payload, code))

    def test_the_row_follows_the_list_and_every_link_in_it_has_a_page(self) -> None:
        for code in locales.LOCALES:
            html = render_home.output_path(code).read_text(encoding="utf-8")
            after_list = html.split('<section id="list"', 1)[1]
            self.assertLess(after_list.index('<div id="homeSections"'), after_list.index('id="readerTuningBanner"'))
            row = after_list.split('class="home-problems"', 1)[1].split("</nav>", 1)[0]
            hrefs = re.findall(r'href="([^"]+)" data-problem="(?!all)', row)
            self.assertEqual(len(hrefs), len(home_sections.PROBLEMS))
            for href in hrefs:
                with self.subTest(code=code, href=href):
                    page = (ROOT / "web" / f"{href.lstrip('/')}.html").read_text(encoding="utf-8")
                    # The row says each page opens with techniques to try.
                    self.assertIn('id="techniques"', page)

    def test_scripted_readers_see_the_row_but_not_the_crawler_copy_of_the_lesson(self) -> None:
        # The head marks a scripted document before the body is parsed and one rule hides the lesson's copy there,
        # so it never paints and never shifts layout for them; crawlers and no-JS readers keep it.
        for code in locales.LOCALES:
            with self.subTest(code=code):
                html = render_home.output_path(code).read_text(encoding="utf-8")
                head = html.split("</head>", 1)[0]
                inline = [body for attrs, body in re.findall(r"<script([^>]*)>(.*?)</script>", head, re.S) if "src=" not in attrs]
                self.assertTrue(any("document.documentElement.setAttribute('data-scripted', '')" in body for body in inline))
                styles = "".join(re.findall(r"<style>(.*?)</style>", head, re.S))
                self.assertIn("html[data-scripted] .home-lesson { display: none; }", styles)
                self.assertNotRegex(styles, r"data-scripted\][^{]*(homeSections|home-problems)")


if __name__ == "__main__":
    unittest.main()
