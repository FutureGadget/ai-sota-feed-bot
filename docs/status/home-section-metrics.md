# Home Section Reach

After the Brief the home page shows one section, the row "What are you trying
to fix?" (`problems`). Until 2026-12-25 it showed seven modules (`storylines`,
`radar`, `weekly`, `playbook`, `map`, `foundations`, `community`). This page
defines how their reach is counted and how the review reads the counts.

The seven are retired (`RETIRED` in `pipeline/home_section_metrics.py`): their
weekly counts stay in the history, and the review no longer judges them. The
review of those seven, due after 2026-12-27, was replaced by the owner's
decision to show the row instead.

## The retirement rule

Three full weeks after a section ships, a section that readers **saw and
never clicked** loses its home slot. With about 18 returning readers a week,
a click rate is noise, so the rule is binary: any reader who clicked the
section keeps it. The owner makes the retirement decision. The system only
reports.

## Events

The home page sends the first two; the other two came from the retired modules:

| Event | Properties | When |
|---|---|---|
| `home_section_view` | `section` | The section is at least half on screen for one second. Once per reader per UTC day. |
| `home_section_click` | `section`, `id`, `position` | A click on a link in the section. For `problems`, `id` is the problem area or `all`. |
| `home_section_collapse` | `section`, `collapsed` | The reader collapsed (`true`) or reopened (`false`) the section by hand. |
| `home_index_click` | `section` | A click on the rail's "Also new" index line for the section. |

`section` is one of `SECTIONS` (`problems`) or `RETIRED`.
Events with any other value are dropped.

## The numbers

For each completed ISO week (Monday 00:00 UTC to the next Monday) and each
section:

- **view_readers**: readers with a `home_section_view`.
- **click_readers**: readers with a `home_section_click`.
- **clicks**: `home_section_click` events.
- **collapses**: `home_section_collapse` events with `collapsed: true`.
  Reopens are not counted.
- **index_clicks**: `home_index_click` events. An index click is a click on
  the rail, not on the section's slot, so it never counts as a click in the
  review.

A **reader** is the north-star reader (`docs/status/north-star-metric.md`): a
`distinct_id` with at least 2 pageviews in the same week. Section events from
ids under that floor are left out of every number and recorded per week as
`non_reader_events`. The floor matters here because the sitemap crawler runs
a real browser with a viewport. It can hold a section on screen for a second,
and under a fresh id each run it would make every section "seen".

## The review

`review_sections` in `pipeline/home_section_metrics.py` reads every week from
the one that contains `release_date` onward and gives each section one status:

- `clicked`: at least one reader clicked it in some week.
- `seen_never_clicked`: readers viewed it and none clicked it.
- `not_seen`: no reader viewed it.

Full weeks are counted from `release_date` to the start of the current ISO
week, because the history holds only completed weeks. A release on Monday
2026-12-07 reaches 3 full weeks on Monday 2026-12-28.

## Where it lives

- **Data:** `data/metrics/home_sections.json`, one row per completed week.
  Each daily sync recomputes the last 4 completed weeks and replaces those
  rows. Older rows stay.
- **Config:** `config/home_section_metrics.yaml` (`release_date`,
  `review_after_weeks`).
- **Daily run:** `feedback-sync.yml` runs `home_section_metrics.py sync`
  then `summary --weeks 4` after the north-star steps. The steps no-op without
  PostHog credentials and cannot block the day's data commit.
- **Ops summary:** `pipeline/ops_daily_summary.py` adds a `home_sections`
  block (the latest week's views, clicking readers and collapses per section)
  and `home_sections_*` fields to its `ops_summary` log line. Once
  `review_after_weeks` full weeks have passed, it also lists the
  `seen_never_clicked` sections (`none` when there are none). Without the data
  file the block is omitted.

## When a section ships

1. Set `release_date` in `config/home_section_metrics.yaml` to the UTC date
   the section reached readers, for example `release_date: 2026-12-08`.
2. Commit it. Until then the ops summary reports counts only.
3. After `review_after_weeks` full weeks, read the `seen_never_clicked` list
   in the ops summary or run
   `python3 pipeline/home_section_metrics.py summary`.
