#!/usr/bin/env python3
"""Check that a video storyboard covers the recap it explains and fits its runtime.

Usage: check_coverage.py --kind daily|weekly --id KEY --narration narration.json --coverage coverage.json

coverage.json:
  {"highlights": [{"i": 0, "scene": "s2", "tier": "lead"}, {"i": 1, "scene": "s3", "tier": "deep"},
                  {"i": 2, "scene": "s5", "tier": "quick", "swap": "reason"}, {"i": 4, "cut": "reason"}],
   (the lead row also carries "picture": {"image": "...", "maps": [["picture part", "real part"], ...],
    "limit": "..."} or {"none": "reason"}; a deep row may carry one)
   "categories": [{"slug": "<category slug>", "scene": "s4"}, {"slug": "...", "cut": "reason"}]}

`i` indexes recap `highlights`, which are in priority order. The lead and deep
tiers must be the first highlights in that order; a highlight that is skipped
for a lower-ranked one must be `quick` with a `swap` reason. The lead declares
its everyday comparison as `picture`: at least two picture-part to real-part
pairs and the limit of the comparison, or `none` with a reason.

Pacing is estimated from the narration before any voice request: sentence
length, the cold open, the scene count, the total runtime, and the lead and
deep scene floors. Exit 0 when all of it holds, else print the problems and
exit 1.
"""
import argparse, json, math, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
MAX_CUT_HIGHLIGHTS = 1
DEEP = {"daily": 2, "weekly": 3}
TIERS = ("lead", "deep", "quick")
MAX_CUT_CATEGORIES = 1
MIN_PICTURE_PAIRS = 2
MAX_SENTENCE_WORDS = 20
COLD_OPEN = {"sentences": 2, "words": 16}
# Same model as assemble.py: each scene is 0.9 s lead + clip + 2.7 s tail, and
# the voice speaks about 2.5 words a second.
SCENE_PAD_S = 3.6
WORDS_PER_S = 2.5
DURATION_S = {"daily": (100, 140), "weekly": (150, 180)}
LEAD_FLOOR_S = {"daily": 35, "weekly": 45}
DEEP_FLOOR_S = 15
MAX_SCENES = {"daily": 8, "weekly": 12}


def said(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def picture_errors(i, picture) -> list[str]:
    if not isinstance(picture, dict):
        return [f"highlights: i {i} picture must be an object"]
    if "none" in picture:
        return [] if said(picture["none"]) else [f"highlights: i {i} picture none needs a reason"]
    errors = []
    if not said(picture.get("image")):
        errors.append(f"highlights: i {i} picture needs an image")
    maps = picture.get("maps")
    pairs = maps if isinstance(maps, list) else []
    if len(pairs) < MIN_PICTURE_PAIRS:
        errors.append(f"highlights: i {i} picture needs at least {MIN_PICTURE_PAIRS} maps pairs")
    if any(not (isinstance(m, list) and len(m) == 2 and said(m[0]) and said(m[1])) for m in pairs):
        errors.append(f"highlights: i {i} picture maps must be [picture part, real part] pairs")
    if not said(picture.get("limit")):
        errors.append(f"highlights: i {i} picture needs a limit")
    return errors


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.?!])\s+", text.strip()) if s]


def scene_seconds(text: str) -> float:
    return SCENE_PAD_S + len(text.split()) / WORDS_PER_S


def pacing(narration: list, coverage: dict, kind: str = "daily") -> list[str]:
    errors: list[str] = []
    texts = {s.get("id"): str(s.get("text") or "") for s in narration}
    for scene, text in texts.items():
        if re.search(r"[:;]", text):
            errors.append(f"narration: {scene} has a colon or semicolon; end the sentence instead")
        for sentence in sentences(text):
            words = len(sentence.split())
            if words > MAX_SENTENCE_WORDS:
                errors.append(f"narration: {scene} has a {words}-word sentence, at most {MAX_SENTENCE_WORDS}: {sentence[:60]!r}")
    if len(narration) > MAX_SCENES[kind]:
        errors.append(f"narration: {len(narration)} scenes, at most {MAX_SCENES[kind]}")
    if narration:
        opener = str(narration[0].get("text") or "")
        if len(sentences(opener)) > COLD_OPEN["sentences"] or len(opener.split()) > COLD_OPEN["words"]:
            errors.append(f"narration: the cold open is {len(sentences(opener))} sentences and {len(opener.split())} words, "
                          f"at most {COLD_OPEN['sentences']} and {COLD_OPEN['words']}")
    low, high = DURATION_S[kind]
    total = sum(scene_seconds(t) for t in texts.values())
    if total > high:
        errors.append(f"narration: about {total:.1f} s estimated, at most {high}; cut {math.ceil((total - high) * WORDS_PER_S)} words or more")
    if total < low:
        errors.append(f"narration: about {total:.1f} s estimated, at least {low}; add {math.ceil((low - total) * WORDS_PER_S)} words or more")
    floors = {"lead": LEAD_FLOOR_S[kind], "deep": DEEP_FLOOR_S}
    for r in coverage.get("highlights") or []:
        floor = floors.get(r.get("tier"))
        if floor and r.get("scene") in texts and scene_seconds(texts[r["scene"]]) < floor:
            errors.append(f"narration: {r['tier']} scene {r['scene']} is about {scene_seconds(texts[r['scene']]):.0f} s estimated, at least {floor}")
    return errors


def check(recap: dict, narration: list, coverage: dict, kind: str = "daily") -> list[str]:
    errors: list[str] = []
    scenes = {s.get("id") for s in narration}
    highlights = recap.get("highlights") or []
    slugs = [c.get("slug") for c in recap.get("categories") or []]

    def entries(name: str, key: str, expected: list) -> int:
        rows = coverage.get(name) or []
        seen = [r.get(key) for r in rows]
        for want in expected:
            if want not in seen:
                errors.append(f"{name}: {key} {want!r} is not mapped")
        for r in rows:
            if r.get(key) not in expected:
                errors.append(f"{name}: unknown {key} {r.get(key)!r}")
            if r.get("scene") is not None and r["scene"] not in scenes:
                errors.append(f"{name}: scene {r['scene']!r} is not in narration.json")
            if r.get("scene") is None and not str(r.get("cut") or "").strip():
                errors.append(f"{name}: {key} {r.get(key)!r} needs a scene or a cut reason")
        return sum(1 for r in rows if r.get("scene") is None)

    cut_h = entries("highlights", "i", list(range(len(highlights))))
    cut_c = entries("categories", "slug", slugs)
    if cut_h > MAX_CUT_HIGHLIGHTS:
        errors.append(f"highlights: {cut_h} cut, at most {MAX_CUT_HIGHLIGHTS}")
    if cut_c > MAX_CUT_CATEGORIES:
        errors.append(f"categories: {cut_c} cut, at most {MAX_CUT_CATEGORIES}")
    rows = [r for r in coverage.get("highlights") or [] if r.get("scene") is not None and isinstance(r.get("i"), int)]
    for r in rows:
        if r.get("tier") not in TIERS:
            errors.append(f"highlights: i {r['i']} needs a tier of {', '.join(TIERS)}")
        if r.get("swap") is not None and (r.get("tier") != "quick" or not str(r["swap"]).strip()):
            errors.append(f"highlights: i {r['i']} swap needs tier quick and a reason")
        if r.get("tier") == "lead" and "picture" not in r:
            errors.append(f"highlights: i {r['i']} lead needs a picture, or picture none with a reason")
        if "picture" in r:
            errors.extend(picture_errors(r["i"], r["picture"]))
    # Eligible = shown and not swapped out, in priority order. The first is the
    # lead and the next DEEP[kind] are deep, so depth follows the recap's ranking.
    eligible = sorted(r["i"] for r in rows if r.get("swap") is None)
    want_deep = eligible[1 : 1 + DEEP[kind]]
    tier = {r["i"]: r.get("tier") for r in rows}
    leads = sorted(i for i, t in tier.items() if t == "lead")
    deeps = sorted(i for i, t in tier.items() if t == "deep")
    if not eligible:
        errors.append("highlights: no lead; every shown highlight is swapped")
    elif leads != eligible[:1]:
        errors.append(f"highlights: lead must be highlight {eligible[0]}, got {leads}")
    if eligible and deeps != want_deep:
        errors.append(f"highlights: deep must be highlights {want_deep}, got {deeps}")
    by_scene: dict = {}
    for r in rows:
        if r.get("tier") in ("lead", "deep"):
            by_scene.setdefault(r["scene"], []).append(r["i"])
    for scene, ids in by_scene.items():
        if len(ids) > 1:
            errors.append(f"highlights: scene {scene!r} carries lead/deep highlights {ids}; one scene each")
    return errors


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["daily", "weekly"], required=True)
    ap.add_argument("--id", required=True)
    ap.add_argument("--narration", required=True)
    ap.add_argument("--coverage", required=True)
    a = ap.parse_args()
    recap = json.loads((ROOT / "data" / a.kind / f"{a.id}.json").read_text(encoding="utf-8"))
    narration = json.loads(Path(a.narration).read_text(encoding="utf-8"))
    coverage = json.loads(Path(a.coverage).read_text(encoding="utf-8"))
    errors = check(recap, narration, coverage, a.kind) + pacing(narration, coverage, a.kind)
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    print("coverage ok")


if __name__ == "__main__":
    main()
