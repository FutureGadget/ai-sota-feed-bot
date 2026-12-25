"""The /models list, each /models/<slug> page and /models/compare must show the
same score, effort level and cost for every model in the committed data."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import collect_models, model_pricing
from pipeline import render_static_pages as render

ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import fs from 'node:fs';
import { compareModels, estimateCost } from %(module)s;
const html = fs.readFileSync(%(page)s, 'utf8');
const lib = [...html.matchAll(/<script>([\\s\\S]*?)<\\/script>/g)].map((m) => m[1]).sort((a, b) => b.length - a.length)[0].replace(/initThemeToggle\\(\\);\\s*run\\(\\);/, '');
const { collapseVariants, renderRow, SORT_OPTIONS } = new Function(lib + '; return { collapseVariants, renderRow, SORT_OPTIONS };')();
const data = JSON.parse(fs.readFileSync(%(data)s, 'utf8'));
const mix = { ...data.agent_mix, writeDuration: 'default' };
const out = {};
for (const m of collapseVariants(data.models)) out[m.url_slug] = { list: m.aa_intelligence_index ?? null, effort: m.variant_label, row: renderRow(m, 1, SORT_OPTIONS[0]) };
for (const r of compareModels(data.models, 'aa_intelligence_index', mix)) {
  const offer = r.model.pricing;
  Object.assign(out[r.model.url_slug], { compare: r.score, compareEffort: r.model.variant_label,
    cost: offer ? estimateCost(offer, mix, Date.parse(offer.checked_at)).cost : null });
}
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is required to run the client pages")
class ModelRadarAgreementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        artifact = render.load_models_artifact()
        cls.offers = {m["url_slug"]: m.get("pricing") for m in artifact["models"]}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(render, "WEB_DIR", Path(tmp)):
            render.write_models_static_json(artifact)
            render.render_model_pages("https://www.llm-digest.com", artifact)
            cls.pages = {p.stem: p.read_text(encoding="utf-8") for p in (Path(tmp) / "models").glob("*.html")}
            probe = Path(tmp) / "probe.mjs"
            probe.write_text(PROBE % {
                "module": json.dumps((ROOT / "web/model-comparison.mjs").as_uri()),
                "page": json.dumps(str(ROOT / "web/models.html")),
                "data": json.dumps(str(Path(tmp) / "models-data.json")),
            }, encoding="utf-8")
            proc = subprocess.run(["node", str(probe)], capture_output=True, text=True, timeout=60)
        assert proc.returncode == 0, proc.stderr
        cls.clients = json.loads(proc.stdout)

    def test_every_surface_shows_the_same_score_and_effort(self) -> None:
        self.assertGreater(len(self.pages), 50)
        for slug, html in self.pages.items():
            with self.subTest(slug):
                shown = re.search(r"AA intelligence index(?: \(([^)]*)\))?</td><td class=\"mr-num\">([\d.]+)<", html)
                client = self.clients[slug]
                self.assertEqual(shown[2] if shown else "-", render.fmt_index_value(client["list"]))
                self.assertEqual(client["compare"], client["list"])
                self.assertEqual(client["compareEffort"], client["effort"])
                if shown and client["effort"]:
                    self.assertEqual(shown[1], render.variant_label_text(client["effort"]).lower())
                    self.assertIn(f'<span class="mr-stat-qualifier">{client["effort"]}</span>', client["row"])

    def test_no_sibling_row_scores_higher_than_the_one_shown(self) -> None:
        rows = json.loads((ROOT / "data/models/latest.json").read_text(encoding="utf-8"))["models"]
        for row in rows:
            if row.get("aa_intelligence_index") is not None:
                self.assertLessEqual(row["aa_intelligence_index"], self.clients[row["url_slug"]]["list"] or 0, row["name"])

    def test_the_offer_is_picked_by_the_cost_the_compare_page_shows(self) -> None:
        mix = collect_models.load_config()["agent_mix"]
        compared = 0
        for slug, client in self.clients.items():
            if client["cost"] is not None:
                compared += 1
                self.assertAlmostEqual(model_pricing.agent_cost(self.offers[slug], mix), client["cost"], msg=slug)
        self.assertGreater(compared, 20)


if __name__ == "__main__":
    unittest.main()
