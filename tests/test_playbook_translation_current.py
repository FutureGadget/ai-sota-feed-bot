"""A localized Playbook edition says whether it is current for its English source.

The reply's `translation_current` lets the Playbook page mark the edition read
in the Editor's Desk. The API (JS) must agree with the renderer's rule (Python,
`i18n_hash_matches`) on every committed edition, in every language.
"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import locales  # noqa: E402
import render_static_pages as render  # noqa: E402

_NODE = """
import { GET } from './api/playbook.js';
import { sourceHashes } from './lib/i18n-source.js';
import fs from 'node:fs';
const asks = JSON.parse(process.env.ASKS);
const out = { replies: {}, hashes: {} };
for (const [locale, date] of asks.editions) {
  const reply = await (await GET(new Request(`https://example.com/api/playbook?locale=${locale}&date=${date}`))).json();
  out.replies[`${locale}/${date}`] = reply.translation_current;
}
for (const date of asks.dates) {
  out.hashes[date] = sourceHashes(JSON.parse(fs.readFileSync(`data/playbook/${date}.json`, 'utf8')));
}
const english = await (await GET(new Request(`https://example.com/api/playbook?date=${asks.dates[0]}`))).json();
out.english_has_flag = 'translation_current' in english;
const [locale, date] = asks.untranslated;
out.untranslated = await (await GET(new Request(`https://example.com/api/playbook?locale=${locale}&date=${date}`))).json();
console.log(JSON.stringify(out));
"""


def english(date: str) -> dict:
    return json.loads((ROOT / "data" / "playbook" / f"{date}.json").read_text(encoding="utf-8"))


class PlaybookTranslationCurrentTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dates = sorted(p.stem for p in (ROOT / "data" / "playbook").glob("2*.json"))
        cls.editions = [
            (code, path.stem)
            for code in locales.others(locales.DEFAULT)
            for path in sorted((ROOT / "data" / "i18n" / code / "playbook").glob("2*.json"))
        ]
        translated = set(cls.editions)
        cls.untranslated = next(
            (code, date) for code in locales.others(locales.DEFAULT) for date in cls.dates if (code, date) not in translated
        )
        asks = json.dumps({"editions": cls.editions, "dates": cls.dates, "untranslated": cls.untranslated})
        done = subprocess.run(
            ["node", "--input-type=module", "-e", _NODE], cwd=ROOT, capture_output=True, text=True, env={**__import__("os").environ, "ASKS": asks},
        )
        if done.returncode:
            raise AssertionError(done.stderr[-2000:])
        cls.out = json.loads(done.stdout)

    def test_the_js_hashes_of_an_english_edition_are_the_python_ones(self) -> None:
        self.assertTrue(self.dates)
        for date in self.dates:
            with self.subTest(date=date):
                source = english(date)
                self.assertEqual(
                    self.out["hashes"][date], sorted({render.i18n_source_hash(source), render._i18n_hash_payload(source)})
                )

    def test_a_localized_edition_is_current_exactly_when_the_renderer_would_call_it_fresh(self) -> None:
        self.assertTrue(self.editions)
        for code, date in self.editions:
            with self.subTest(locale=code, date=date):
                artifact = json.loads((ROOT / "data" / "i18n" / code / "playbook" / f"{date}.json").read_text(encoding="utf-8"))
                fresh = render.i18n_hash_matches(str(artifact.get("source_hash") or ""), english(date))
                self.assertIs(self.out["replies"][f"{code}/{date}"], fresh)

    def test_an_english_edition_carries_no_flag(self) -> None:
        self.assertFalse(self.out["english_has_flag"])

    def test_a_language_without_the_edition_gets_the_english_one_as_current(self) -> None:
        reply = self.out["untranslated"]
        self.assertIs(reply["translation_current"], True)
        self.assertEqual({k: v for k, v in reply.items() if k != "translation_current"}, english(self.untranslated[1]))


if __name__ == "__main__":
    unittest.main()
