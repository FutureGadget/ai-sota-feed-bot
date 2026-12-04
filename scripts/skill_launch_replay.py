"""Replay Skill Radar launch detection against live GitHub, writing nothing.

Runs the launch discovery channel (config/skills.yaml `discovery.launch`),
tree-checks its candidates for SKILL.md, and prints every young skill repo with
its stars and velocity, marking the ones `launches` would flag. Use it to tune
the thresholds before the 6h workflow writes data/skills/launches.json.

    python3 scripts/skill_launch_replay.py
    python3 scripts/skill_launch_replay.py --min-stars 100 --min-stars-per-day 15
    python3 scripts/skill_launch_replay.py --out /tmp/launches.json
"""

from __future__ import annotations

import argparse
import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import collect_skills as cs  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--min-stars", type=int, default=None)
    parser.add_argument("--min-stars-per-day", type=float, default=None)
    parser.add_argument("--max-age-days", type=int, default=None)
    parser.add_argument("--max-candidates", type=int, default=None)
    parser.add_argument("--out", type=Path, default=None, help="also write the launches payload here")
    args = parser.parse_args(argv)

    cfg = copy.deepcopy(cs.load_config())
    launches = cfg.setdefault("launches", {})
    for key, value in (("min_stars", args.min_stars), ("min_stars_per_day", args.min_stars_per_day),
                       ("max_age_days", args.max_age_days)):
        if value is not None:
            launches[key] = value

    token = cs.github_token()
    if not token:
        print("skill_launch_replay_failed reason=no_github_token")
        return 1
    # A throwaway ETag path: a 304 would hide the tree this replay needs.
    client = cs.GitHubClient(token, cfg, etag_path=Path("/dev/null"))
    client.etags = {}
    now = cs.utc_now()

    if args.max_candidates is not None:
        cfg["discovery"]["launch"]["max_candidates"] = args.max_candidates
    launch_only = {**cfg, "discovery": {**cfg["discovery"], "momentum": {}, "topics": [], "seed_repos": []}}
    pool = cs.candidate_pool(client, launch_only, family_names=[], now=now)
    slowest = min((cs.stars_per_day(e["stars"], e["item"].get("created_at"), now) for e in pool.values()), default=0)
    repos: dict[str, dict] = {}
    for name, entry in pool.items():
        record = cs.normalize_repo(entry["item"])
        tree = client.tree(name, record.get("default_branch"), conditional=False) or []
        skills, inventory = cs.inventory_from_tree(
            tree, name, int(cfg["discovery"].get("max_skills_per_repo", 400)),
            exclude_parts=cfg["filters"].get("exclude_path_parts") or [],
        )
        if not inventory["unique_skills"]:
            continue
        record.update(inventory, skills=skills, first_seen=now.date().isoformat())
        repos[name] = record

    cs.assign_capabilities([skill for repo in repos.values() for skill in repo["skills"]], cfg)
    payload, flagged = cs.detect_launches(repos, cfg, now, previous={}, history={})
    print(
        f"skill_launch_replay candidates={len(pool)} skill_repos={len(repos)} flagged={len(flagged)} "
        f"slowest_candidate_per_day={slowest:.1f} requests={client.requests_made} thresholds=max_age_days:{launches.get('max_age_days')},"
        f"min_stars:{launches.get('min_stars')},min_stars_per_day:{launches.get('min_stars_per_day')}"
    )
    if args.out:
        cs.write_json(args.out, payload)
    rows = sorted(repos.values(), key=lambda repo: -cs.stars_per_day(repo["stars"], repo["created_at"], now))
    for repo in rows:
        mark = "LAUNCH" if repo["full_name"] in flagged else "-"
        per_day = cs.stars_per_day(repo["stars"], repo["created_at"], now)
        age = (now - cs.parse_dt(repo["created_at"])).total_seconds() / 86400.0
        names = ",".join(skill["name"] for skill in repo["skills"][:4])
        print(f"{mark}\t{repo['full_name']}\tstars={repo['stars']}\tage_days={age:.1f}\t"
              f"per_day={per_day:.1f}\tskills={repo['unique_skills']}\t{names}\t{repo['description'][:90]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
