# Recap Playbook integration

Daily and weekly recaps may show a compact **Playbook takeaway** below an
article when the regular Playbook agent produced a validated card for that
exact source.

## Product contract

- Playbook is the canonical editorial source for `problem → apply → result`.
- Recap agents summarize and categorize news; they never duplicate those fields.
- Matching is exact and deterministic through
  `sid = sha256(normalized source_url)[:16]`. Titles are never matched.
- Weekly recaps show at most five takeaways; daily recaps show at most three.
- Missing, invalid, or unmatched Playbook data leaves the recap unchanged.
- `/playbook` remains the complete action archive.

## Card kinds

`source-backed` cards are eligible for recap embedding and require:

- stable `id`
- exact `source_url` copied from the input bundle
- matching `source_sid`
- `problem`, `apply`, and `result`
- `topic_url`, the Agent Know-How topic whose page lists the card
- `evidence.kind` and `evidence.note`
- `evidence.quote`, in editions dated 2026-12-26 or later: the source's
  supporting sentence, word for word (several passages joined with ` … `)

`evergreen` cards represent durable wiki guidance. They
remain visible on `/playbook`, and are not eligible for recap embedding unless
a future agent run creates a separate source-backed card.

## Evidence semantics

- `source-measured`: the primary source reports a measured result.
- `source-claimed`: a vendor or project claims the result. The UI labels it
  `Source claim`.
- `editorial-inference`: a qualitative expected outcome. Inferred results may
  not contain unsupported percentages, multipliers, latency figures, benchmark
  scores, or guarantees.

## Source quotes

The agent opens the source before it writes a card, and writes no card when the
page does not open or does not support the claim. In an edition dated
2026-12-26 or later `build_playbook_index.py` refuses a source-backed card
(`playbook_common.quote_errors`) when:

- `evidence.quote` is missing;
- a number in `title` or `result` (and in `problem` on an
  `editorial-inference` card) is not in the quote.

A number matches in any format of the same value: `2.5M` and "2.5 million",
"six points" and `6-point`, `800 ms` and "0.8 seconds", `40%` and "39.7%". A
percentage never matches a multiplier, so `65x` fails against "65%". Numbers
that belong to a name (`GPT-6.1`, `Opus 4.8`, `P95`), dates and years are not
checked. A number written as a word in the card is not checked. The validator
cannot tell whether the quote is really on the page; that stays the agent's job.

The quote is stored and served in the API JSON. No page shows it.

## Routine order

```text
build Playbook input
→ agent writes Playbook edition
→ validate and build source-index.json
→ build recap input
→ agent writes recap
→ render recap with source-card overlay
```

Weekly input includes news, releases, research, and papers so actionable
engineering work can support the weekly narrative. Daily remains news-first.

## Rendering

The inline block uses the Playbook hierarchy:

1. Problem
2. Apply — visually dominant
3. Expected
4. Evidence label and guide link

The article title continues to link to the original source. The guide link uses
the card on its `/topic/<slug>#<card id>` page when present, otherwise the
canonical Playbook edition.
