# What is new: models and skills

A reader sees at a glance that a model or a skill came out: one line in the
home page's masthead ("New: 7 models · 3 agent skill repos") and a "New" label
on each of those entries. Code: `pipeline/whats_new.py`.

## What counts as new

| | New for | Counted from |
|---|---|---|
| Model | 7 days | Its release date, the oldest of its effort levels. A model no source dates yet counts from the day OpenRouter listed it |
| Skill setup | 14 days | The creation of its oldest repository on GitHub |

The label's tooltip names the basis: "Released Dec 21, 2026", "Listed Dec 24,
2026" or "Repository created Dec 17, 2026". The day we first tracked an entry
never counts. The windows are `new` in `config/home_sections.yaml`.

Skills have the longer window because a repository needs about a week of star
history to reach the Rising list. For that reason the home line says "New",
not "New this week". Only the Rising list labels setups. New repositories that
Skill Radar flagged as launches but did not rank (`data/skills/launches.json`)
are not counted: that list has no quality gate and holds copies of known
projects.

## Where it shows

- **Home page**, every language: the last line of the masthead, on the default
  view only. A part with nothing new is left out, and with neither there is no
  line. It is static HTML in the `whats-new-seed` region.
- **`/models`**: a "New" tag on the row and a "New only (n)" button
  (`?new=1`). The home line links to `/models?new=1#list`, so its count is the
  list the reader lands on. The button is absent when nothing is new, and an
  old `?new=1` link then shows every model.
- **`/skills`**: a "New" badge in "Rising this week" (`/skills#rising`).

Clicks on the home line are `recap_link_click` events with `track: whats-new`.

## How it stays current

No routine has a step for it. Every deploy and hourly feed run renders the line
and the labels again from the data the model and skill refreshes commit.

"Today" is the newest check time in the committed data, not the clock, so an
unchanged repository renders the same pages. The two refreshes share it on the
home page and on `/skills`, so a label expires even while one of them is down.

`tests/test_whats_new.py` checks the windows, that the line's counts equal the
labels behind its links, and that the line goes away when nothing is new.
