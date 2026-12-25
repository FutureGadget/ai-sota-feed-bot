"""Validate Playbook editions and rebuild the index the web/API serve from.

Scans ``data/playbook/<date>.json`` files, validates each against the edition
schema, then writes:

- ``data/playbook/index.json``  -> list of edition summaries (newest first)
- ``data/playbook/latest.json`` -> the most recent edition in full
- ``data/playbook/source-index.json`` -> source-sid lookup for recap overlays

Run this after an agent writes a new edition (the SKILL does this
automatically). The /playbook page + /api/playbook read these two files.

Usage:
    python build_playbook_index.py            # rebuild + validate
    python build_playbook_index.py --check    # validate only, non-zero on error
"""

from __future__ import annotations

import argparse
import sys

from playbook_common import (
    DATE_FILE_RE,
    PLAYBOOK_DIR,
    build_source_index,
    load_json,
    repeated_card_ids,
    validate_edition,
    wiki_topics,
    write_json,
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="validate only; do not write index")
    args = ap.parse_args()

    edition_files = sorted(
        p for p in PLAYBOOK_DIR.glob("*.json") if DATE_FILE_RE.match(p.name)
    )

    entries = []
    editions = []
    errors_total = 0
    topics = wiki_topics()
    for path in edition_files:
        data = load_json(path, None)
        errs = validate_edition(data, topics)
        if errs:
            errors_total += len(errs)
            print(f"[invalid] {path.name}:", file=sys.stderr)
            for e in errs:
                print(f"  - {e}", file=sys.stderr)
            continue
        cards = data.get("cards", [])
        editions.append(data)
        entries.append(
            {
                "date": data["date"],
                "title": data["title"],
                "generated_at": data.get("generated_at"),
                "card_count": data.get("card_count", len(cards)),
                "path": path.name,
            }
        )

    entries.sort(key=lambda e: str(e.get("date")), reverse=True)
    source_index, source_errors = build_source_index(editions)
    if source_errors:
        errors_total += len(source_errors)
        for error in source_errors:
            print(f"[invalid] source-index: {error}", file=sys.stderr)
    id_errors = repeated_card_ids(editions)
    errors_total += len(id_errors)
    for error in id_errors:
        print(f"[invalid] {error}", file=sys.stderr)

    # An index without the invalid editions would unpublish them, so nothing is written.
    if errors_total:
        print(f"validation failed: {errors_total} error(s)", file=sys.stderr)
        sys.exit(1)
    if args.check:
        print(f"ok: {len(entries)} edition(s) valid")
        return

    write_json(PLAYBOOK_DIR / "index.json", entries)
    write_json(PLAYBOOK_DIR / "source-index.json", source_index)
    if entries:
        latest = load_json(PLAYBOOK_DIR / entries[0]["path"], None)
        if latest is not None:
            write_json(PLAYBOOK_DIR / "latest.json", latest)

    print(f"index rebuilt: {len(entries)} edition(s), playbook_indexed={len(source_index)}")


if __name__ == "__main__":
    main()
