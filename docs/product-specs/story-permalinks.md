# Story permalink UX contract

Story permalinks answer one question: **is this source worth opening, and where
does it fit?** They are concise source briefs, not article mirrors.

## Reading order

1. **Source identity** — headline, publisher, and publication date.
2. **In brief** — the deterministic short summary or release highlights.
3. **Supporting context** — editorial why-it-matters and storyline continuity,
   when available.
4. **Feed lens** — relevant topic labels without ranking diagnostics.
5. **Continue reading** — the original source is the primary action; the
   matching daily brief is secondary. No link to the live feed: it holds 24
   hours, so it no longer had the story on about 99% of pages.
6. **Earlier in this storyline** or **Earlier releases of this project** — up to
   four older members of the narrated storyline the story belongs to, or older
   releases of the same GitHub repository. Nothing else qualifies: a shared
   title word or feed is not a relation, and a page without either has no block.

The page must never reproduce the full RSS/article body. Thin historical pages
still explain their source and direct the reader outward.

## Visual behavior

Story pages use the shared instrument-paper palette, condensed display
typography, and monospace provenance labels. Their signature is the
source-dossier header and a clear source exit gate. Supporting context uses a
two-column ruled layout on wide screens and stacks on mobile.

Light/dark themes, visible keyboard focus, 44 px actions, and reduced-motion
behavior follow the site-wide accessibility contract.

## Which story pages search engines index (2026-12-25)

Every stored story keeps its page, so a shared link always opens. A page is in
the sitemap and open to indexing only when one of these is true:

- A daily or weekly recap, a topic, a Playbook card, a Foundations concept or
  an active narrated storyline cites it (`cited_stories`).
- It is on topic and shows at least 50 words of its own, headline aside
  (`STORY_INDEX_MIN_WORDS`, `story_words`).

Every other page says `noindex,follow` and is left out of the sitemap, in every
language. The rule runs at each render, so a story that a recap cites tomorrow
is indexed tomorrow. Code: `render_story_pages` in
`pipeline/render_static_pages.py`; test: `tests/test_search_surface.py`.
