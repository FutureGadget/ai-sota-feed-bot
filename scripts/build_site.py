#!/usr/bin/env python3
"""Render static pages and stage the Vercel static output tree."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.build_skill_lab import referenced_same_origin_artifacts  # noqa: E402

PUBLIC_DIR = ROOT / "public"
PUBLIC_WEB_DIR = PUBLIC_DIR / "web"

# web/ subdirectories that must also exist at the deployment root because pages
# reference them with root-relative, extensioned URLs (see the staging step).
ROOT_ASSET_DIRS = ("mascot", "universe", "og", "fonts", "install")

# Directories of leaf pages: one pre-rendered file per URL, where
# `/<dir>/<name>` is the page `web/<dir>/<name>.html`. They are moved out of
# public/web to public/<dir>, so the asset layer (html_handling
# auto-trailing-slash) serves `/<dir>/<name>` before the Worker runs. A page
# served through the Worker counts toward the Workers Free plan's 100,000
# requests a day, and crawlers reading the story archive used 93% of it on
# 2026-12-11. Moved, not copied: the free plan allows 20,000 asset files.
# Each directory's index.html is a shell and stays behind for the Worker route
# table. Add a directory here only if every page in it has that 1:1 URL
# (tests/test_leaf_pages.py checks it against STATIC_REWRITES).
LEAF_PAGE_DIRS = tuple(
    f"{prefix}{name}"
    for prefix in ("", "ko/", "zh-tw/", "ru/")
    for name in (
        "story",
        "storyline",
        "daily",
        "weekly",
        "community/daily",
        "community/weekly",
        "topic",
        "foundations",
        "models",
        "skills",
    )
)


def stage_skill_lab_artifacts(sources: list[Path]) -> None:
    """Stage only evidence referenced by validated Lab records."""
    source_root = (ROOT / "web" / "lab-artifacts").resolve()
    targets = (PUBLIC_DIR / "lab-artifacts", PUBLIC_WEB_DIR / "lab-artifacts")
    for target in targets:
        if target.exists():
            shutil.rmtree(target)
    for source in sources:
        relative = source.resolve().relative_to(source_root)
        for target in targets:
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
    print(f"site Lab artifacts staged: {len(sources)} referenced files")


# Top-level folders of web/ that are not copied to public/web/. lab-artifacts
# is staged by stage_skill_lab_artifacts. og/ is staged to /og/ below, which is
# the only address pages use for share images; a second copy under /web/og/
# would only count against the Workers Free cap of 20,000 files per deploy.
WEB_COPY_SKIP = ("lab-artifacts", "og")


def web_copy_ignore(web_root):
    """shutil.copytree ignore that skips WEB_COPY_SKIP at the top of web/ only."""
    web_root = Path(web_root).resolve()

    def ignore(directory, names):
        if Path(directory).resolve() != web_root:
            return set()
        return {name for name in names if name in WEB_COPY_SKIP}

    return ignore


def stage_leaf_pages(public_dir: Path = PUBLIC_DIR) -> int:
    """Move leaf pages from public/web/<dir> to public/<dir>; return the count."""
    moved = 0
    for name in LEAF_PAGE_DIRS:
        source = public_dir / "web" / name
        target = public_dir / name
        if target.exists():
            shutil.rmtree(target)
        if not source.is_dir():
            continue
        for page in sorted(source.glob("*.html")):
            if page.name == "index.html":
                continue
            target.mkdir(parents=True, exist_ok=True)
            page.rename(target / page.name)
            moved += 1
        if not any(source.iterdir()):
            source.rmdir()
    return moved


def main() -> None:
    # Lab records are authored source data. Refuse to publish if their validated
    # index or latest snapshot is missing or stale relative to those sources.
    subprocess.run(
        [sys.executable, "pipeline/build_skill_lab.py", "--check"],
        cwd=ROOT,
        check=True,
    )
    lab_artifacts = referenced_same_origin_artifacts()
    # The wiki and Foundations indexes are published as committed: the
    # translations were written for them. Compiled here they would take story
    # titles and storyline labels from the hourly feed's store as it is now, and
    # every topic or concept whose cited title had changed would read as stale
    # in production only.
    subprocess.run(
        [sys.executable, "pipeline/render_static_pages.py"],
        cwd=ROOT,
        check=True,
    )
    if PUBLIC_WEB_DIR.exists():
        shutil.rmtree(PUBLIC_WEB_DIR)
    PUBLIC_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        ROOT / "web",
        PUBLIC_WEB_DIR,
        ignore=web_copy_ignore(ROOT / "web"),
    )
    stage_skill_lab_artifacts(lab_artifacts)
    print(f"site static output staged: {PUBLIC_WEB_DIR}")
    print(f"site leaf pages staged at their URLs: {stage_leaf_pages()} files")

    # Shell and index pages are served from /web/* via the Worker route table
    # (leaf pages were moved to their URLs above), but the brand and
    # icon assets are referenced from the site root (e.g. /logo.png in emails
    # and the Organization JSON-LD, /favicon.svg, /og-default.png, the PWA
    # manifest). Vercel only serves files that physically exist under the output
    # dir, and rewrites are a fallback that never fires when a request has a
    # file extension, so these must be copied to the public root or they 404.
    root_assets = [p for p in (ROOT / "web").glob("*") if p.is_file() and p.suffix != ".html"]
    for asset in root_assets:
        shutil.copy2(asset, PUBLIC_DIR / asset.name)
    print(f"site root assets staged: {len(root_assets)} files")

    # Asset subdirectories referenced root-relative from page markup:
    #   mascot/  -> `/mascot/mascot.js`   ES module import (every page shell)
    #   universe/-> `/universe/universe.js` ES module import (/map orbit view)
    #   og/      -> `/og/<name>.png`      per-edition og:image (pipeline/og_cards.py)
    #   install/ -> `/install/<name>.png` install dialog screenshots (the web app manifests)
    # Same rule as the brand assets above: a request with a file extension is
    # served only if the file physically exists at that path — the /web/*
    # rewrites never fire for it. The root-asset copy above is non-recursive,
    # so each of these must be staged to the public root explicitly or the
    # request 404s. Add any new root-relative asset dir here.
    for name in ROOT_ASSET_DIRS:
        src = ROOT / "web" / name
        if src.is_dir():
            shutil.copytree(src, PUBLIC_DIR / name, dirs_exist_ok=True)
            print(f"site root assets staged: {name}/ -> {PUBLIC_DIR / name}")


if __name__ == "__main__":
    main()
