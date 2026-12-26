"""Regression coverage for the Skill Radar collector (docs/ideas/agent-skill-radar.md).

The cases here encode the measured failures from the 2026-11-01 probes, so the
mistakes cannot come back silently:

- ``path.endswith("skill.md")`` matched docs like ``verification-skill.md``
- per-harness vendoring inflated one skill into 15 rows
- description text was useless for family detection, skill-name overlap was not
- harness names made every skill look on-lens
- the shelf needs hysteresis or it flaps week to week
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import collect_skills as cs  # noqa: E402
import function_tests  # noqa: E402

NOW = datetime(2026, 11, 1, 12, 0, 0, tzinfo=timezone.utc)


def _repo(name, stars=1000, forks=100, age_days=120, skills=(), description="", license="MIT", **extra):
    created = (NOW - timedelta(days=age_days)).isoformat()
    record = {
        "full_name": name,
        "owner": name.split("/")[0],
        "id": extra.pop("id", abs(hash(name)) % 10**8),
        "stars": stars,
        "forks": forks,
        "created_at": created,
        "pushed_at": extra.pop("pushed_at", NOW.isoformat()),
        "archived": False,
        "fork": False,
        "license": license,
        "description": description,
        "skills": [{"name": skill, "path": f"skills/{skill}/SKILL.md"} for skill in skills],
        "unique_skills": len(skills),
        "layouts": ["skills"],
        "first_seen": extra.pop("first_seen", (NOW - timedelta(days=age_days)).date().isoformat()),
        "default_branch": "main",
    }
    record.update(extra)
    return record


# --------------------------------------------------------------------------- #
# skill files
# --------------------------------------------------------------------------- #


def test_is_skill_path_requires_exact_basename():
    assert cs.is_skill_path("skills/architect/SKILL.md")
    assert cs.is_skill_path("SKILL.md")
    assert cs.is_skill_path("plugins/pstack/.codex-plugin/prompts/create-verification-skill.md") is False
    assert cs.is_skill_path("docs/skills.md") is False
    assert cs.is_skill_path("") is False


def test_parse_frontmatter_expands_block_scalars():
    text = (
        "---\n"
        "name: report-writer\n"
        "description: |-\n"
        "  Write the weekly report.\n"
        "  Mention every risk.\n"
        "---\n"
        "\n# Report writer\n"
    )
    parsed = cs.parse_frontmatter(text)
    assert parsed is not None
    assert parsed["name"] == "report-writer"
    assert "weekly report" in parsed["description"]
    assert "every risk" in parsed["description"]


def test_parse_frontmatter_rejects_missing_frontmatter():
    assert cs.parse_frontmatter("# just markdown\n") is None
    assert cs.parse_frontmatter("") is None


def test_dedupe_collapses_harness_vendored_copies():
    entries = [
        {"path": ".cursor/skills/impeccable/SKILL.md", "sha": "a"},
        {"path": ".claude/skills/impeccable/SKILL.md", "sha": "a"},
        {"path": "skills/impeccable/SKILL.md", "sha": "a"},
        {"path": "docs/ja-JP/skills/impeccable/SKILL.md", "sha": "a"},
        {"path": "skills/other/SKILL.md", "sha": "b"},
    ]
    records = cs.dedupe_skills(entries, "pbakaus/impeccable")
    assert [record["name"] for record in records] == ["impeccable", "other"]
    impeccable = records[0]
    assert impeccable["copies"] == 4
    # Committed census is metadata only: a name and a copy count. Paths, shas
    # and per-copy layouts were most of the artifact size and are not read.
    assert set(impeccable) == {"name", "copies"}


def test_layout_and_locale_detection():
    assert cs.layout_of("skills/x/SKILL.md") == "skills"
    assert cs.layout_of(".agents/skills/x/SKILL.md") == ".agents"
    assert cs.layout_of("SKILL.md") == "root"
    assert cs.locale_of("docs/zh-CN/skills/x/SKILL.md") == "zh-CN"
    assert cs.locale_of("skills/x/SKILL.md") is None


def test_inventory_from_tree_ignores_skill_md_suffix_docs():
    tree = [
        {"path": "skills/architect/SKILL.md", "sha": "1"},
        {"path": "plugins/pstack/.codex-plugin/prompts/create-verification-skill.md", "sha": "2"},
        {"path": "README.md", "sha": "3"},
    ]
    skills, meta = cs.inventory_from_tree(tree, "a/pstack", max_skills=400)
    assert [skill["name"] for skill in skills] == ["architect"]
    assert meta["skill_files"] == 1
    assert meta["layouts"] == ["skills"]


# --------------------------------------------------------------------------- #
# families
# --------------------------------------------------------------------------- #


def test_containment_does_not_punish_added_skills():
    base = {"architect", "arena", "automate-me", "blast-radius"}
    port = set(base) | {"extra-one", "extra-two"}
    assert cs.containment(base, port) == 1.0, "a port that adds skills is still the same line"
    # Containment is always 1.0 for a subset, so it cannot be the only guard:
    # a tiny inventory is 'contained' by anything. build_families requires a
    # minimum absolute overlap and comparable inventory sizes for exactly that.
    assert cs.containment(base, {"architect"}) == 1.0


def test_build_families_does_not_fold_small_repos_into_mega_collections():
    mega = [f"skill-{index}" for index in range(200)]
    repos = {
        "aggregator/all-skills": _repo("aggregator/all-skills", stars=9000, skills=mega),
        "solo/tiny-set": _repo("solo/tiny-set", stars=50, skills=["skill-1", "skill-2", "skill-3"]),
    }
    families = cs.build_families(repos)
    tiny = next(family for family in families.values() if "solo/tiny-set" in family["members"])
    assert tiny["members"] == ["solo/tiny-set"]


def test_build_families_clusters_ports_but_not_name_collisions():
    skills = ["architect", "arena", "automate-me", "benchmark-checklist"]
    repos = {
        "backnotprop/pstack": _repo("backnotprop/pstack", stars=3315, skills=skills),
        "michael-denyer/pstack-claude": _repo("michael-denyer/pstack-claude", stars=3725, skills=skills),
        # Same name, different concept, shipped no skills at all.
        "peadar/pstack": _repo("peadar/pstack", stars=273, age_days=5000, skills=[], description="Print stack traces from running processes"),
        # Same word in the name, no relationship.
        "nutlope/hallmark": _repo("nutlope/hallmark", stars=44561, skills=["hallmark"], description="Anti-AI-slop design skill"),
        "banquets/hallmark-banquets": _repo("banquets/hallmark-banquets", stars=0, skills=[], description="Hallmark Banquets venue site"),
    }
    families = cs.build_families(repos)
    pstack = next(family for family in families.values() if "backnotprop/pstack" in family["members"])
    assert pstack["lead"] == "michael-denyer/pstack-claude"
    assert set(pstack["members"]) == {"backnotprop/pstack", "michael-denyer/pstack-claude"}
    # An unrelated repo with the same word in its name stays a singleton.
    banquets = next(family for family in families.values() if "banquets/hallmark-banquets" in family["members"])
    assert banquets["members"] == ["banquets/hallmark-banquets"]
    assert not any("peadar/pstack" in family["members"] and len(family["members"]) > 1
                   for family in families.values())


def test_build_families_joins_explicit_port_without_skill_overlap():
    repos = {
        "garrytan/gstack": _repo("garrytan/gstack", stars=138559, skills=["brainstorm", "plan", "ship", "review"]),
        # A wrapper ships no skill files but says where it came from.
        "ahacad/gstack": _repo("ahacad/gstack", stars=54, skills=[], description="Claude Code plugin wrapper for garrytan/gstack"),
        # Renamed inventory, explicit derivation.
        "thanh/gstack-windows": _repo("thanh/gstack-windows", stars=37, skills=["w-1", "w-2"], description="Hardened Windows port of gstack"),
        # Unrelated repo that happens to mention a stack.
        "someone/stack-tool": _repo("someone/stack-tool", stars=900, skills=[], description="A stack trace viewer"),
    }
    families = cs.build_families(repos)
    gstack = next(family for family in families.values() if family["lead"] == "garrytan/gstack")
    assert "ahacad/gstack" in gstack["members"]
    assert "thanh/gstack-windows" in gstack["members"]
    assert "someone/stack-tool" not in gstack["members"]


def test_unique_skill_count_is_not_copy_count():
    repos = {
        "pbakaus/impeccable": _repo(
            "pbakaus/impeccable",
            skills=["impeccable"],
            unique_skills=1,
            skill_files=15,
        )
    }
    families = cs.build_families(repos)
    assert next(iter(families.values()))["unique_skills"] == 1


# --------------------------------------------------------------------------- #
# capability + lens
# --------------------------------------------------------------------------- #


def _taxonomy():
    cfg = cs.load_config()
    return cfg


def test_harness_names_do_not_make_a_design_skill_on_lens():
    cfg = _taxonomy()
    taxonomy = cfg["capabilities"]["taxonomy"]
    harness = cfg["capabilities"]["harness_tokens"]
    slug, hits = cs.classify_capability(
        "hallmark",
        "Anti-AI-slop design skill for Claude Code, Cursor, and Codex.",
        taxonomy,
        harness,
    )
    assert slug == "frontend-design", "a design skill stays a design skill after harness stripping"
    assert cs.lens_tier(cs.capability_weight(cfg, slug), cfg["capabilities"]["lens"]) == "off"


def test_code_review_skill_stays_on_lens_even_when_it_names_a_harness():
    cfg = _taxonomy()
    slug, _ = cs.classify_capability(
        "requesting-code-review",
        "Use when completing tasks before merging to verify the work: request a code review of the diff in Claude Code.",
        cfg["capabilities"]["taxonomy"],
        cfg["capabilities"]["harness_tokens"],
    )
    assert slug == "code-review"
    assert cs.lens_tier(cs.capability_weight(cfg, slug), cfg["capabilities"]["lens"]) == "core"


def test_assign_capabilities_uses_cache_and_llm_fallback():
    cfg = _taxonomy()
    skills = [
        {"name": "hallmark", "description": "Anti-AI-slop design skill for Claude Code"},
        {"name": "mystery", "description": "Does a thing"},
    ]
    # `hallmark` classifies by keyword, so only `mystery` should reach the LLM.
    calls = []

    def fake_llm(pending):
        calls.append([item["skill"]["name"] for item in pending])
        return {item["key"]: "tooling-mcp" for item in pending}

    counts, cache = cs.assign_capabilities(skills, cfg, cache={}, llm_assigner=fake_llm)
    assert calls == [["mystery"]]
    assert skills[1]["capability"] == "tooling-mcp"
    assert skills[1]["capability_source"] == "llm"
    assert counts["uncategorized"] == 0
    assert cache

    # Second pass: cache hit, no second LLM call.
    again = [{"name": "mystery", "description": "Does a thing"}]
    _, _ = cs.assign_capabilities(again, cfg, cache=cache, llm_assigner=fake_llm)
    assert again[0]["capability"] == "tooling-mcp"
    assert len(calls) == 1


def test_openrouter_assigner_is_off_without_model_or_key():
    cfg = _taxonomy()
    cfg["capabilities"]["llm"]["model"] = ""
    assert cs.openrouter_assigner(cfg) is None
    cfg["capabilities"]["llm"]["model"] = "some/model"
    previous = os.environ.pop("OPENROUTER_API_KEY", None)
    try:
        assert cs.openrouter_assigner(cfg) is None
    finally:
        if previous is not None:
            os.environ["OPENROUTER_API_KEY"] = previous


# --------------------------------------------------------------------------- #
# ranking
# --------------------------------------------------------------------------- #

class BoardTest(unittest.TestCase):
    """Ranking tests that write artifacts; needs an isolated DATA_DIR."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.board_dir = Path(self._tmp.name)
        (self.board_dir / "history").mkdir(parents=True, exist_ok=True)
        history = {
            "2026-10-25": {"new/rising": {"stars": 100, "forks": 4, "skills": 3}},
            "2026-11-01": {
                "new/rising": {"stars": 1900, "forks": 60, "skills": 3},
                "backnotprop/pstack": {"stars": 3315, "forks": 235, "skills": 40},
                "nutlope/hallmark": {"stars": 44561, "forks": 2361, "skills": 1},
            },
        }
        for day, snapshot in history.items():
            cs.write_json(self.board_dir / "history" / f"{day}.json", snapshot)
        self._previous = (cs.DATA_DIR, cs.HISTORY_DIR)
        cs.DATA_DIR = self.board_dir
        cs.HISTORY_DIR = self.board_dir / "history"

    def tearDown(self) -> None:
        cs.DATA_DIR, cs.HISTORY_DIR = self._previous
        self._tmp.cleanup()

    def test_rank_board_writes_lanes_with_separate_models(self) -> None:
        board = cs.rank_board(_artifacts(), cs.load_config(), now=NOW)

        rising = {entry["id"] for entry in board["lanes"]["rising"]}
        shelf = {entry["id"] for entry in board["lanes"]["shelf"]}

        assert "new-rising" in rising
        velocity = {entry["id"]: entry["velocity_7d"] for entry in board["lanes"]["rising"]}
        assert velocity["new-rising"] == 1800, "momentum needs the snapshot from a week ago, not only the newest"
        assert "new-rising" not in shelf, "a 5-day-old repo is not a reference"
        assert "michael-denyer-pstack-claude" in shelf
        assert "nutlope-hallmark" not in shelf, "an off-lens design skill is not admitted"
        assert board["counts"]["off_lens_excluded"] == 1
        assert shelf.isdisjoint(rising), "rising and shelf must not share entries"
        assert any(entry["reason"] for entry in board["lanes"]["rising"])

        assert board["lanes"]["practitioners"]
        for row in board["lanes"]["practitioners"]:
            assert row["id"] and row["members"], "the family page is rendered from the row's own record"
        assert board["counts"]["capabilities"] >= 1
        assert json.loads((self.board_dir / "latest.json").read_text())["schema_version"] == cs.SCHEMA_VERSION

    def test_capability_board_picks_one_representative_per_capability(self) -> None:
        board = cs.rank_board(_artifacts(), cs.load_config(), now=NOW)
        by_capability = {entry["capability"]: entry for entry in board["capabilities"]}
        assert "code-review" in by_capability
        representative = by_capability["code-review"]["representative"]
        assert representative["id"] == "michael-denyer-pstack-claude"
        assert representative["skill"]["name"] == "code-review"
        # One family may not represent two capabilities on the same board.
        families_used = [entry["representative"]["id"] for entry in board["capabilities"]]
        assert len(families_used) == len(set(families_used))
        assert "frontend-design" not in by_capability, "off-lens capabilities are not board groups"
        # One representative plus at most two alternates, never the whole inventory.
        assert len(by_capability["code-review"]["alternates"]) <= 2

    def test_rank_board_is_idempotent_and_persists_shelf_state(self) -> None:
        cfg = cs.load_config()
        first = cs.rank_board(_artifacts(), cfg, now=NOW)
        first_shelf = {entry["id"] for entry in first["lanes"]["shelf"]}

        second = cs.rank_board(_artifacts(), cfg, now=NOW)
        assert first_shelf == {entry["id"] for entry in second["lanes"]["shelf"]}

        state = json.loads((self.board_dir / "state.json").read_text())
        assert set(state["shelf"]) == first_shelf


    # --------------------------------------------------------------------------- #
    # discovery
    # --------------------------------------------------------------------------- #

    def test_one_stray_skill_cannot_create_a_capability_group(self) -> None:
        """A marketing bundle with a single "onboarding" skill must not claim
        codebase-navigation; the gate needs two name-matching skills."""
        artifacts = _artifacts()
        artifacts["repos"]["solo/marketing"] = _repo(
            "solo/marketing", stars=50000, forks=5000, age_days=200,
            skills=["onboarding", "campaign-copy"],
            description="Marketing skills for growth teams",
        )
        artifacts["families"] = cs.build_families(artifacts["repos"])
        board = cs.rank_board(artifacts, cs.load_config(), now=NOW)
        groups = {entry["capability"]: entry for entry in board["capabilities"]}
        assert "codebase-navigation" not in groups or groups["codebase-navigation"]["representative"]["lead"] != "solo/marketing"

    def test_capability_group_needs_two_name_matching_skills(self) -> None:
        artifacts = _artifacts()
        board = cs.rank_board(artifacts, cs.load_config(), now=NOW)
        assert board["capabilities"], "the fixture setup has two code-review skills"
        for entry in board["capabilities"]:
            assert "provisional" not in entry



def test_percentile_map_spans_zero_to_one():
    assert cs.percentile_map({"a": 1, "b": 2, "c": 3}) == {"a": 0.0, "b": 0.5, "c": 1.0}
    assert cs.percentile_map({}) == {}


def test_velocity_uses_the_baseline_seven_days_back():
    history = {
        "2026-10-20": {"a/x": {"stars": 100}},
        "2026-10-25": {"a/x": {"stars": 150}},
        "2026-11-01": {"a/x": {"stars": 400}},
    }
    assert cs.velocity(history, "a/x", NOW) == 250
    assert cs.velocity(history, "a/missing", NOW) is None


def test_velocity_over_a_longer_span_is_scaled_to_a_week() -> None:
    history = {
        (NOW.date() - timedelta(days=14)).isoformat(): {"a/x": {"stars": 100}},
        NOW.date().isoformat(): {"a/x": {"stars": 240}},
    }
    assert cs.velocity(history, "a/x", NOW) == 70


def test_novelty_decays():
    assert cs.novelty_score(NOW.date().isoformat(), NOW) == 1.0
    assert cs.novelty_score((NOW - timedelta(days=9)).date().isoformat(), NOW) < 0.2
    assert cs.novelty_score(None, NOW) == 0.0


def _artifacts():
    repos = {
        "new/rising": _repo(
            "new/rising", stars=1900, forks=60, age_days=5,
            skills=["code-review", "testing", "eval-benchmark"],
            description="Agent orchestration and evaluation harness",
        ),
        "backnotprop/pstack": _repo(
            "backnotprop/pstack", stars=3315, forks=235, age_days=159,
            skills=["architect", "arena", "code-review", "requesting-code-review",
                    "unit-test", "test-suite"],
            description="Skills and principles for rigorous engineering",
        ),
        "michael-denyer/pstack-claude": _repo(
            "michael-denyer/pstack-claude", stars=3725, forks=343, age_days=159,
            skills=["architect", "arena", "code-review", "requesting-code-review",
                    "unit-test", "test-suite"],
            description="Port of pstack for other harnesses",
        ),
        "nutlope/hallmark": _repo(
            "nutlope/hallmark", stars=44561, forks=2361, age_days=187,
            skills=["hallmark"], description="Anti-AI-slop design skill",
        ),
    }
    families = cs.build_families(repos)
    return {"repos": repos, "families": families}


def test_shelf_hysteresis_stops_flapping():
    previous = ["kept", "decayed"]
    scores = {"kept": 0.31, "decayed": 0.10, "newcomer": 0.40, "nearly": 0.34}
    members = cs.apply_shelf_hysteresis(
        previous, scores, ["kept", "decayed", "newcomer", "nearly"], entry=0.35, margin=0.05
    )
    assert members == {"kept", "newcomer"}
    assert "decayed" not in members, "an existing entry leaves once it decays past the margin"
    assert "nearly" not in members, "a new entry needs the full entry score"


def test_discovery_queries_cover_every_channel():
    cfg = cs.load_config()
    sweeps = cs.discovery_queries(cfg, ["pstack"], now=NOW)
    assert {sweep.channel for sweep in sweeps} == {"launch", "momentum", "topic", "family"}
    momentum = [sweep for sweep in sweeps if sweep.channel == "momentum"]
    assert momentum == [cs.StarFloorSweep("momentum", f"created:>{cfg['discovery']['momentum']['created_after']}",
                                 cfg["discovery"]["momentum"]["min_stars"])]
    paged = [sweep for sweep in sweeps if isinstance(sweep, cs.PagedSweep)]
    assert {sweep.channel for sweep in paged} == {"topic", "family"}
    assert any("topic:agent-skills" in sweep.query for sweep in paged)
    family = [sweep.query for sweep in paged if sweep.channel == "family"]
    assert family == [f"pstack in:name stars:>={cfg['discovery']['family']['min_stars']}"], \
        "an unstarred re-upload of a collection is not a port"


def _stars_item(name, stars):
    return {"full_name": name, "stargazers_count": stars}


def test_star_floor_enumeration_returns_every_repo_past_the_search_cap():
    repos = [_stars_item(f"low/r{index}", 800 + index) for index in range(2500)]
    repos += [_stars_item(f"top/r{index}", 50000 + 37 * index) for index in range(1100)]
    repos += [_stars_item("under/floor", 799)]
    client = FakeGitHub(search={"created:>": repos})
    found = cs.enumerate_star_floor(client, "created:>2026-01-01", 800)
    names = [item["full_name"] for item in found]
    assert len(names) == len(set(names)) == 3600, "every repo once, including the 1,100 in the open top range"
    assert "under/floor" not in names
    assert "low/r0" in names, "the floor repo is the one a top-1,000 read loses first"


def test_a_short_page_mid_list_does_not_end_the_query():
    repos = [_stars_item(f"young/r{index}", 150 + index) for index in range(846)]
    client = FakeGitHub(search={"created:>": repos}, short_pages={5})
    found = {item["full_name"] for item in cs.enumerate_star_floor(client, "created:>2026-11-25", 150)}
    assert len(found) == 845, "GitHub served 99 of 100 on page 5 and the sweep stopped at 499 of 846"
    assert "young/r0" in found, "the repos at the star floor are on the last page"
    paged = cs.search_pages(client, "created:>2026-11-25 stars:>=150", max_pages=7)
    assert len(paged) == 699


def test_an_unsplittable_range_over_the_cap_is_logged_as_truncated():
    client = FakeGitHub(search={"created:>": [_stars_item(f"same/r{index}", 800) for index in range(1200)]})
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        found = cs.enumerate_star_floor(client, "created:>2026-01-01", 800)
    assert len(found) == cs.SEARCH_RESULT_CAP
    assert 'skills_search_truncated query="created:>2026-01-01 stars:800..800" total=1200' in out.getvalue()


# --------------------------------------------------------------------------- #
# path hygiene and family sweep names
# --------------------------------------------------------------------------- #


def test_test_fixtures_are_not_inventory():
    assert cs.is_excluded_path("test/fixtures/context-bill/tree-a/alpha/SKILL.md", ["test", "fixtures"])
    assert cs.is_excluded_path("node_modules/pkg/SKILL.md", ["node_modules"]) is True
    assert cs.is_excluded_path("skills/alpha/SKILL.md", ["test", "fixtures"]) is False
    # Excluding a part must not exclude a skill that merely has it in the name.
    assert cs.is_excluded_path("skills/fixtures-guide/SKILL.md", ["fixtures"]) is False
    assert cs.is_excluded_path("fixtures-guide/SKILL.md", ["fixtures"]) is False


def test_root_level_skills_report_root_layout():
    assert cs.layout_of("autoplan/SKILL.md") == "root"
    assert cs.layout_of("SKILL.md") == "root"
    assert cs.layout_of("skills/x/SKILL.md") == "skills"


def test_family_sweep_uses_whole_names_and_strips_harness_suffix():
    cfg = cs.load_config()
    repos = {
        "michael-denyer/pstack-claude": _repo("michael-denyer/pstack-claude", stars=3725, skills=["a", "b", "c"]),
        "backnotprop/pstack": _repo("backnotprop/pstack", stars=3315, skills=["a", "b", "c"]),
        "Egonex-AI/Understand-Anything": _repo("Egonex-AI/Understand-Anything", stars=89620, skills=["a", "b"]),
        "someone/skills": _repo("someone/skills", stars=9000, skills=["a"]),
    }
    names = cs.family_sweep_names(repos, cfg)
    assert "pstack-claude" not in names
    assert names.count("pstack") == 1
    assert "understand" not in names, "generic words must not consume a sweep"
    assert "anything" not in names
    assert "skills" not in names


def test_generic_shared_skill_names_do_not_merge_unrelated_repos():
    generic = ["plan", "review", "test", "ship", "spec"]
    repos = {
        "morluto/rea": _repo("morluto/rea", stars=418500, skills=generic),
        "anthropics/skills": _repo("anthropics/skills", stars=186334, skills=generic),
        "other/harness": _repo("other/harness", stars=90000, skills=generic),
    }
    families = cs.build_families(repos, stopwords=["skills", "claude"])
    assert len(families) == 3, "skill names alone must never prove a family"
    assert all(len(family["members"]) == 1 for family in families.values())


def test_explicit_reference_matching_is_word_bounded_and_ignores_generic_names():
    repos = {
        "morluto/rea": _repo("morluto/rea", stars=418500, skills=["a", "b", "c"]),
        "someone/create-things": _repo(
            "someone/create-things", stars=900, skills=["x", "y", "z"],
            description="Derived from creative work already in progress",
        ),
        "other/skills": _repo("other/skills", stars=5000, skills=["p", "q", "r"]),
        "port/maker": _repo(
            "port/maker", stars=10, skills=["d", "e", "f"],
            description="Port of rea for other harnesses",
        ),
    }
    families = cs.build_families(repos, stopwords=["skills"])

    def members_of(name):
        family = next(item for item in families.values() if name in item["members"])
        return set(family["members"])

    assert "morluto/rea" in members_of("port/maker"), "an explicit 'port of <name>' is a real pointer"
    assert "morluto/rea" not in members_of("someone/create-things"), "'already' must not match 'rea'"
    assert members_of("other/skills") == {"other/skills"}, "a generic name is not a pointer"


def test_census_never_stores_skill_content():
    """The committed census is metadata. Bodies would be tens of thousands of
    files and would grow without bound."""
    tree = [{"path": "skills/architect/SKILL.md", "sha": "1"}]
    skills, _ = cs.inventory_from_tree(tree, "a/pstack", max_skills=400)
    assert skills == [{"name": "architect", "copies": 1}]


def test_slim_repo_skills_normalizes_cached_inventories():
    repos = {
        "a/x": {
            "skills": [
                {"name": "alpha", "copies": 2, "path": "skills/alpha/SKILL.md", "sha": "deadbeef",
                 "layouts": ["skills"], "locales": []}
            ]
        }
    }
    cs.slim_repo_skills(repos)
    assert repos["a/x"]["skills"] == [{"name": "alpha", "copies": 2}]


def test_prune_repos_drops_repos_unseen_inside_retention():
    cfg = cs.load_config()
    cfg["discovery"]["retention_days"] = 45
    repos = {
        "old/repo": {"last_seen": (NOW - timedelta(days=90)).date().isoformat()},
        "fresh/repo": {"last_seen": (NOW - timedelta(days=3)).date().isoformat()},
        "never/seen": {"first_seen": (NOW - timedelta(days=1)).date().isoformat()},
    }
    kept = cs.prune_repos(repos, NOW, cfg)
    assert set(kept) == {"fresh/repo", "never/seen"}


# --------------------------------------------------------------------------- #
# capability gate (replaces the per-group "provisional" label)
# --------------------------------------------------------------------------- #


def test_keyword_matching_is_word_bounded():
    cfg = _taxonomy()
    taxonomy, harness = cfg["capabilities"]["taxonomy"], cfg["capabilities"]["harness_tokens"]
    # "memo" must not match "memory", and "paper" must not match "paperclip".
    assert cs.classify_capability("memory-forensics", "", taxonomy, harness)[0] != "docs-files"
    assert cs.classify_capability("create-paperclip-bundled-skill", "", taxonomy, harness)[0] != "research"
    # Real matches still work, including across hyphen normalization.
    assert cs.classify_capability("pptx-deck-context", "", taxonomy, harness)[0] == "docs-files"
    assert cs.classify_capability("db-citation-fixer", "", taxonomy, harness)[0] == "research"


def test_percentile_map_gives_ties_the_same_rank():
    values = {"a": 0, "b": 0, "c": 0, "d": 5}
    result = cs.percentile_map(values)
    assert result["a"] == result["b"] == result["c"]
    assert result["d"] == 1.0
    assert result["a"] < result["d"]


# --------------------------------------------------------------------------- #
# launches: discovery channel and detection
# --------------------------------------------------------------------------- #


def _search_item(name, stars, age_days, fork=False, archived=False):
    return {
        "id": abs(hash(name)) % 10**8,
        "full_name": name,
        "owner": {"login": name.split("/")[0]},
        "description": f"{name} does a thing",
        "stargazers_count": stars,
        "forks_count": 3,
        "created_at": (NOW - timedelta(days=age_days)).isoformat(),
        "pushed_at": NOW.isoformat(),
        "archived": archived,
        "fork": fork,
        "license": {"spdx_id": "MIT"},
        "topics": [],
        "default_branch": "main",
    }


STARS_QUALIFIER = re.compile(r"\s*stars:(>=)?(\d+)(?:\.\.(\d+))?")


class FakeGitHub:
    """Serves search results, repo metadata and trees; counts every call."""

    def __init__(self, search=None, repos=None, trees=None, short_pages=()):
        self.search = search or {}
        self.short_pages = set(short_pages)
        self.repos = repos or {}
        self.trees = trees or {}
        self.calls = []
        self.requests_made = 0
        self.core_remaining = None

    def search_page(self, query, page, per_page=100):
        self.calls.append(("search", query, page))
        match = STARS_QUALIFIER.search(query)
        base = STARS_QUALIFIER.sub("", query).strip()
        items = [item for prefix, items in self.search.items() if base.startswith(prefix) for item in items]
        if match:
            lo = int(match.group(2))
            hi = None if match.group(1) or match.group(3) is None else int(match.group(3))
            items = [item for item in items
                     if item["stargazers_count"] >= lo and (hi is None or item["stargazers_count"] <= hi)]
        items.sort(key=lambda item: -item["stargazers_count"])
        start = (page - 1) * per_page
        if start >= cs.SEARCH_RESULT_CAP:
            return None
        end = min(start + per_page, cs.SEARCH_RESULT_CAP) - (1 if page in self.short_pages else 0)
        return {"total_count": len(items), "items": items[start:end]}

    def repo(self, full_name):
        self.calls.append(("repo", full_name))
        searched = (item for items in self.search.values() for item in items if item["full_name"] == full_name)
        return self.repos.get(full_name) or next(searched, None)

    def tree(self, full_name, branch):
        self.calls.append(("tree", full_name))
        return self.trees.get(full_name, [])

    def tree_calls(self):
        return [call[1] for call in self.calls if call[0] == "tree"]


MOMENTUM = "created:>2026-01-01"
LAUNCH = "created:>2026-10-"
SKILL_TREE = [{"path": "skills/train-bot/SKILL.md", "sha": "1"}]


def _launch_cfg(**launches):
    cfg = cs.load_config()
    cfg["discovery"] = {**cfg["discovery"], "momentum": {}, "topics": [], "seed_repos": []}
    cfg["launches"] = {**cfg["launches"], **launches}
    return cfg


def _momentum_cfg(**discovery):
    cfg = _launch_cfg()
    cfg["discovery"].update({"momentum": {"created_after": "2026-01-01", "min_stars": 800}}, **discovery)
    return cfg


def _later(hours):
    return NOW + timedelta(hours=hours)


def test_launch_sweep_covers_the_detector_age_window_from_its_star_floor():
    cfg = cs.load_config()
    sweeps = [sweep for sweep in cs.discovery_queries(cfg, now=NOW) if sweep.channel == "launch"]
    since = (NOW.date() - timedelta(days=cfg["launches"]["max_age_days"])).isoformat()
    assert sweeps == [cs.StarFloorSweep("launch", f"created:>{since}", cfg["launches"]["min_stars"])], \
        "a repo the detector could flag is never unsearched"
    assert not [s for s in cs.discovery_queries(cfg) if s.channel == "launch"], "no clock, no dated query"


class CollectTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "skills"
        (self.dir / "history").mkdir(parents=True)
        self._previous = (cs.DATA_DIR, cs.HISTORY_DIR)
        cs.DATA_DIR, cs.HISTORY_DIR = self.dir, self.dir / "history"

    def tearDown(self) -> None:
        cs.DATA_DIR, cs.HISTORY_DIR = self._previous
        self._tmp.cleanup()

    def checked(self):
        return cs.read_json(self.dir / "checked.json", {})

    def test_launch_candidates_cost_one_tree_call_and_only_skill_repos_are_kept(self) -> None:
        items = [_search_item("skill/new", stars=400, age_days=2), _search_item("app/new", stars=500, age_days=2)]
        client = FakeGitHub(
            search={"created:>": items},
            trees={"skill/new": SKILL_TREE, "app/new": [{"path": "README.md", "sha": "2"}]},
        )
        out = cs.collect(_launch_cfg(), client, now=NOW)
        assert set(out["repos"]) == {"skill/new"}, "a new repo without SKILL.md is not census data"
        assert not [call for call in client.calls if call[0] == "repo"], "the search item is the metadata"
        assert out["repos"]["skill/new"]["discovered_via"] == ["launch"]
        assert out["repos"]["skill/new"]["skills"] == [{"name": "train-bot", "copies": 1}]

    def test_a_failed_tree_request_is_retried_next_run(self) -> None:
        cfg = _launch_cfg()
        app = _search_item("app/new", stars=500, age_days=2)
        client = FakeGitHub(search={"created:>": [app]}, trees={"app/new": None})
        cs.collect(cfg, client, now=NOW)
        assert "app/new" not in self.checked(), "a failed tree request is not a check"
        client.calls.clear()
        cs.collect(cfg, client, now=_later(6))
        assert client.tree_calls() == ["app/new"]

    def test_a_skill_repo_below_twelve_hundred_bigger_momentum_repos_is_in_the_census(self) -> None:
        bigger = [_search_item(f"big/r{index}", stars=5000 + index, age_days=100) for index in range(1300)]
        anneal = _search_item("google/anneal", stars=2357, age_days=16)
        client = FakeGitHub(search={MOMENTUM: bigger + [anneal]}, trees={"google/anneal": SKILL_TREE})
        out = cs.collect(_momentum_cfg(), client, now=NOW)
        assert "google/anneal" in out["repos"], "the old 1,200-repo cut kept only the highest-starred"
        assert out["repos"]["google/anneal"]["discovered_via"] == ["momentum"]

    def test_a_no_skill_momentum_candidate_is_remembered_not_stored_until_it_ships_a_skill(self) -> None:
        app = _search_item("app/big", stars=9000, age_days=100)
        client = FakeGitHub(search={MOMENTUM: [app]}, trees={"app/big": [{"path": "README.md", "sha": "2"}]})
        cfg = _momentum_cfg()
        out = cs.collect(cfg, client, now=NOW)
        assert out["repos"] == {}, "a repo without a skill holds no census slot"
        assert self.checked() == {"app/big": app["pushed_at"]}

        client.calls.clear()
        cs.collect(cfg, client, now=_later(6))
        assert client.tree_calls() == [], "same pushed_at, same tree"

        app["pushed_at"] = _later(8).isoformat()
        client.trees["app/big"] = SKILL_TREE
        out = cs.collect(cfg, client, now=_later(12))
        assert client.tree_calls() == ["app/big"]
        assert set(out["repos"]) == {"app/big"}, "a project that ships a skill later is found on its next push"
        assert self.checked() == {}

    def test_an_unpushed_member_costs_no_tree_request_and_keeps_its_inventory(self) -> None:
        repo = _search_item("skill/kit", stars=3000, age_days=100)
        client = FakeGitHub(search={MOMENTUM: [repo]}, trees={"skill/kit": SKILL_TREE})
        cfg = _momentum_cfg()
        cs.collect(cfg, client, now=NOW)

        client.calls.clear()
        out = cs.collect(cfg, client, now=_later(6))
        assert client.tree_calls() == []
        assert out["repos"]["skill/kit"]["skills"] == [{"name": "train-bot", "copies": 1}]
        assert out["repos"]["skill/kit"]["inventory_pushed_at"] == repo["pushed_at"]

        repo["pushed_at"] = _later(8).isoformat()
        client.trees["skill/kit"] = SKILL_TREE + [{"path": "skills/review/SKILL.md", "sha": "4"}]
        out = cs.collect(cfg, client, now=_later(12))
        assert client.tree_calls() == ["skill/kit"]
        assert [skill["name"] for skill in out["repos"]["skill/kit"]["skills"]] == ["review", "train-bot"]

    def test_a_failed_member_fetch_keeps_the_inventory_and_retries_next_run(self) -> None:
        repo = _search_item("skill/kit", stars=3000, age_days=100)
        client = FakeGitHub(search={MOMENTUM: [repo]}, trees={"skill/kit": SKILL_TREE})
        cfg = _momentum_cfg()
        cs.collect(cfg, client, now=NOW)

        repo["pushed_at"] = _later(2).isoformat()
        client.trees["skill/kit"] = None
        out = cs.collect(cfg, client, now=_later(6))
        assert out["repos"]["skill/kit"]["skills"] == [{"name": "train-bot", "copies": 1}]

        client.calls.clear()
        client.trees["skill/kit"] = SKILL_TREE
        out = cs.collect(cfg, client, now=_later(12))
        assert client.tree_calls() == ["skill/kit"], "the push the failed fetch missed is still due"
        assert out["repos"]["skill/kit"]["inventory_pushed_at"] == repo["pushed_at"]

        client.calls.clear()
        cs.collect(cfg, client, now=_later(18))
        assert client.tree_calls() == [], "a successful retry settles the push"

    def test_a_member_whose_skills_are_all_removed_leaves_the_census(self) -> None:
        repo = _search_item("skill/kit", stars=3000, age_days=100)
        client = FakeGitHub(search={MOMENTUM: [repo]}, trees={"skill/kit": SKILL_TREE})
        cfg = _momentum_cfg()
        cs.collect(cfg, client, now=NOW)

        repo["pushed_at"] = _later(2).isoformat()
        client.trees["skill/kit"] = [{"path": "README.md", "sha": "2"}]
        out = cs.collect(cfg, client, now=_later(6))
        assert "skill/kit" not in out["repos"]
        assert self.checked() == {"skill/kit": repo["pushed_at"]}

    def test_the_tree_budget_fetches_by_tier_and_converges(self) -> None:
        member = _search_item("member/kit", stars=900, age_days=100)
        pushed = _search_item("pushed/app", stars=9000, age_days=100)
        client = FakeGitHub(search={MOMENTUM: [member, pushed]}, trees={"member/kit": SKILL_TREE})
        cs.collect(_momentum_cfg(), client, now=NOW)

        member["pushed_at"] = pushed["pushed_at"] = _later(1).isoformat()
        launch = _search_item("launch/new", stars=200, age_days=2)
        unchecked = [_search_item("unchecked/small", stars=2000, age_days=100),
                     _search_item("unchecked/big", stars=3000, age_days=100)]
        client.search[MOMENTUM] += unchecked
        client.search[LAUNCH] = [launch]
        cfg = _momentum_cfg(max_tree_requests_per_run=2)
        rounds = []
        for run in range(4):
            client.calls.clear()
            cs.collect(cfg, client, now=_later(6 * (run + 1)))
            rounds.append(client.tree_calls())
        assert rounds == [
            ["member/kit", "launch/new"],
            ["unchecked/big", "unchecked/small"],
            ["pushed/app"],
            [],
        ], "members, launch, never checked, then pushed since checked; stars descending inside a tier"
        assert set(self.checked()) == {"launch/new", "unchecked/big", "unchecked/small", "pushed/app"}

    def test_only_a_seed_no_search_returned_costs_a_repo_request(self) -> None:
        found = _search_item("seed/found", stars=3000, age_days=100)
        client = FakeGitHub(
            search={MOMENTUM: [found]},
            repos={"seed/alone": _search_item("seed/alone", stars=40, age_days=900)},
            trees={"seed/found": SKILL_TREE, "seed/alone": SKILL_TREE},
        )
        out = cs.collect(_momentum_cfg(seed_repos=["seed/found", "seed/alone"]), client, now=NOW)
        assert [call for call in client.calls if call[0] == "repo"] == [("repo", "seed/alone")]
        assert set(out["repos"]) == {"seed/found", "seed/alone"}

    def test_retired_state_files_are_removed(self) -> None:
        retired = [self.dir / "launch_checked.json", self.dir.parent / "cache" / "skills_etags.json"]
        for path in retired:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("{}")
        cs.collect(_launch_cfg(), FakeGitHub(), now=NOW)
        assert not any(path.exists() for path in retired)


def _young(name, stars, age_days, skills=("train-bot",), **extra):
    return _repo(name, stars=stars, age_days=age_days, skills=skills, **extra)


def _detect(*args, **kwargs):
    return cs.detect_launches(*args, namesakes=lambda repo: [], **kwargs)


def test_launch_needs_a_young_skill_repo_past_both_floors():
    cfg = _launch_cfg(max_age_days=14, min_stars=150, min_stars_per_day=20)
    repos = {
        "fast/young": _young("fast/young", stars=600, age_days=3),       # flagged
        "few/stars": _young("few/stars", stars=100, age_days=1),        # 100 a day, under 150 stars
        "slow/young": _young("slow/young", stars=200, age_days=13),     # 15 a day
        "too/old": _young("too/old", stars=5000, age_days=20),          # past the age window
        "no/skills": _young("no/skills", stars=900, age_days=2, skills=()),
        "off/lens": _young("off/lens", stars=900, age_days=2, description="React UI design system for landing pages"),
    }
    payload, added, _ = _detect(repos, cfg, NOW)
    assert added == ["fast/young"]
    launch = payload["launches"]["fast/young"]
    assert launch["url"] == "https://github.com/fast/young"
    assert launch["stars"] == 600 and launch["stars_per_day"] == 200.0 and launch["age_days"] == 3.0
    assert launch["skills"] == ["train-bot"] and launch["skill_count"] == 1
    assert launch["detected_at"] == NOW.isoformat()
    assert set(launch) >= {"description", "created_at", "first_seen", "capability", "lens", "license"}


def test_recent_census_velocity_flags_a_project_that_shipped_its_skill_late():
    cfg = _launch_cfg(max_age_days=14, min_stars=150, min_stars_per_day=20)
    repos = {"late/skill": _young("late/skill", stars=330, age_days=12)}   # 27.5 lifetime, under 30
    cfg["launches"]["min_stars_per_day"] = 30
    assert _detect(repos, cfg, NOW)[1] == []
    two_days_ago = (NOW - timedelta(days=2)).date().isoformat()
    history = {two_days_ago: {"late/skill": {"stars": 150}}}             # 180 in ~2.5 days
    payload, added, _ = _detect(repos, cfg, NOW, history=history)
    assert added == ["late/skill"]
    assert payload["launches"]["late/skill"]["stars_per_day"] > 60


def test_a_launch_is_flagged_once_and_never_rewritten():
    cfg = _launch_cfg()
    repos = {"fast/young": _young("fast/young", stars=600, age_days=3, id=42)}
    first, _, _ = _detect(repos, cfg, NOW)
    later = NOW + timedelta(hours=6)
    repos["fast/young"]["stars"] = 2000
    second, added, _ = _detect(repos, cfg, later, previous=first)
    assert added == []
    assert second["launches"]["fast/young"] == first["launches"]["fast/young"]
    renamed = {"fast/renamed": _young("fast/renamed", stars=2000, age_days=3, id=42)}
    assert _detect(renamed, cfg, later, previous=second)[1] == [], "a rename is not a launch"


def test_launch_retention_prunes_old_entries_but_outlives_the_age_window():
    cfg = _launch_cfg(retention_days=90)
    old = {"launches": {"old/launch": {"full_name": "old/launch", "forks": 5, "detected_at": (NOW - timedelta(days=91)).isoformat()},
                        "kept/launch": {"full_name": "kept/launch", "forks": 5, "detected_at": (NOW - timedelta(days=89)).isoformat()}}}
    payload, _, _ = _detect({}, cfg, NOW, previous=old)
    assert set(payload["launches"]) == {"kept/launch"}
    cfg = _launch_cfg(retention_days=1, max_age_days=14)
    recent = {"launches": {"a/b": {"full_name": "a/b", "forks": 5, "detected_at": (NOW - timedelta(days=10)).isoformat()}}}
    payload, _, _ = _detect({}, cfg, NOW, previous=recent)
    assert "a/b" in payload["launches"], "pruning inside the age window would let it be flagged again"


COPIES = [  # (name, stars, forks) as flagged on 2026-12-24
    ("jok0navarro9/browser-use", 182, 0), ("L3iborisov07/goose-ai", 178, 0),
    ("galihteixeira/langchain", 184, 0), ("cachekernel2/openai-agents-sdk", 188, 0),
]
KNOWN = [
    ("browser-use/browser-use", 124376), ("aaif-goose/goose", 58241), ("langchain-ai/langchain", 151197),
    ("openai/openai-agents-python", 31577), ("kataras/iris", 25540),
]


def _github_with_known_projects():
    items = [_search_item(name, stars=stars, age_days=900) for name, stars in KNOWN]
    # GitHub's in:name match is loose: it returns every repo with the word in its name.
    return FakeGitHub(search={name.split("/")[1].removesuffix("-python"): [item, _search_item("x/awesome-" + name.split("/")[1], stars=9000, age_days=900)]
                              for (name, _), item in zip(KNOWN, items)})


def _detect_live(repos, client, previous=None, now=NOW):
    cfg = _launch_cfg()
    return cs.detect_launches({r["full_name"]: r for r in repos}, cfg, now, previous=previous,
                              namesakes=cs.namesake_lookup(client, cfg))


def test_a_repo_nobody_forked_is_held_until_somebody_does():
    kit = _young("montes59/typescript-strict-kit", stars=287, forks=0, age_days=1)
    client = _github_with_known_projects()
    payload, added, held = _detect_live([kit], client)
    assert added == [] and payload["launches"] == {} and held == {kit["full_name"]: "no_forks"}
    assert client.calls == [], "a mass upload costs no search requests"
    kit["forks"] = 30
    assert _detect_live([kit], client, previous=payload)[1] == [kit["full_name"]]


def test_a_copy_of_a_known_project_is_held_even_with_a_few_forks():
    for forks in (0, 2):
        repos = [_young(name, stars=stars, forks=forks, age_days=2) for name, stars, _ in COPIES]
        _, added, held = _detect_live(repos, _github_with_known_projects())
        assert added == [] and set(held) == {name for name, _, _ in COPIES}, (forks, held)
        assert set(held.values()) == {"namesake" if forks else "no_forks"}


def test_genuine_projects_near_a_known_name_still_pass():
    repos = [
        _young("JLSteenwyk/iris", stars=177, forks=4, age_days=5),               # shares a word with kataras/iris
        _young("acme/langchain-mcp-bridge", stars=300, forks=1, age_days=5),     # an integration
        _young("browser-use/browser-use-sdk", stars=300, forks=1, age_days=5),   # the project's own account
        _young("stubbi/qed", stars=157, forks=1, age_days=4),                    # few forks, own name
    ]
    _, added, held = _detect_live(repos, _github_with_known_projects())
    assert set(added) == {repo["full_name"] for repo in repos} and held == {}


def test_a_failed_name_search_holds_the_repo_for_the_next_run():
    client = FakeGitHub()
    client.search_page = lambda *args, **kwargs: None
    _, added, held = _detect_live([_young("stubbi/qed", stars=157, forks=1, age_days=4)], client)
    assert added == [] and held == {"stubbi/qed": "namesake_unknown"}


def test_launches_flagged_before_the_fork_floor_are_removed_unless_forked_since():
    def record(name, forks):
        return {"full_name": name, "forks": forks, "stars": 287, "detected_at": (NOW - timedelta(days=2)).isoformat()}
    previous = {"launches": {n: record(n, f) for n, f in [("fake/kit", 0), ("late/forks", 0), ("gone/repo", 3)]}}
    payload, _, _ = _detect_live([_young("late/forks", stars=900, forks=13, age_days=10)], FakeGitHub(), previous)
    assert set(payload["launches"]) == {"late/forks", "gone/repo"}


load_tests = function_tests.load_tests_for(__name__)


if __name__ == "__main__":
    unittest.main()
