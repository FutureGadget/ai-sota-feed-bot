# Daily knowledge-wiki maintenance

Maintain the agent-engineering knowledge wiki backing `/map` and
`/topic/<slug>`.

Before acting, read these contracts completely:

1. `.agents/routines/COMMON.md`
2. `AGENTS.md`, especially **Product Positioning**
3. `.agents/skills/wiki-curator/SKILL.md`
4. `config/wiki_schema.md`
5. `.agents/skills/writing-style/SKILL.md`

The schema is authoritative if it disagrees with the skill.

## Run the routine

The wiki-curator skill owns the domain steps. Run it in order, exactly as
written: build the ingest bundle, file genuinely new on-brand stories as dated
entries under `data/wiki/entries/<slug>/`, update topic overviews only where
the synthesis changed, recheck the patterns the bundle names, then lint the full existing graph. One override: skip
the skill's own commit/push step — this routine's own commit and publish steps
below replace it.

Edit only `data/wiki/`; the renderer rewrites the pages. Read `data/raw/`,
`data/stories/`, and `data/storylines/` only as evidence.

## Final verification

```bash
python pipeline/build_wiki.py --check
python pipeline/build_wiki.py
```

Fix all schema or reference errors and repeat until the command reports
`WIKI_BUILD_OK`.

If there is nothing genuinely new, no pattern to recheck and no lint issue, exit successfully
without changing files or creating an empty commit.

Otherwise, run `python pipeline/render_static_pages.py` successfully, then
stage only:

```text
data/wiki/
web/map.html
web/topic/
web/ko/topic/
web/ru/topic/
web/zh-tw/topic/
```

Discard every other file the renderer changed. Keep the commit data-only and
use:

```text
wiki: <slugs touched>
```

Publish directly to `main` using the shared rebase-and-retry contract in
`COMMON.md`. Do not open a pull request or publish to a feature branch.

Report the nodes created or updated, patterns rechecked and what changed, lint issues fixed, validation result,
commit status, and push status.
