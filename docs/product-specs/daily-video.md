# Daily explainer video

A 100-140 s narrated video that teaches the day's lead story step by step, explains the next two
and names the rest, shown on the daily recap page.

## Reader behavior
- `/daily` and `/daily/<date>` show a "Prefer to watch?" block after the "In 30
  seconds" intro and before the category list. The text brief stays first.
- The block shows the YouTube thumbnail with a play button. Nothing loads from
  YouTube until the reader presses play, which swaps in a `youtube-nocookie.com`
  iframe.
- The block is a `<section id="video">`, so `/daily/<date>#video` scrolls straight to it.
- A recap without `video` renders exactly as before.

## Data contract
`data/daily/<date>.json` may contain `video: {youtube_id, title?, duration_s?}`.
`youtube_id` must be 11 characters of `A-Za-z0-9_-`; `validate_recap` rejects
anything else and the renderers ignore an invalid id. Only the id is stored. The
video file is never committed.

## Production
`.agents/routines/daily-video/` (skill `.agents/skills/daily-video/`) runs after
the daily recap routine. It uploads first and attaches `video` only after the
upload succeeds. Setup and failure handling:
`docs/how-to/daily-video-routine.md`.

## Weekly
The weekly recap has the same block and contract; see `weekly-video.md`.
Both kinds share the pipeline in `.agents/skills/video-common/`.

## Content rules
News facts come only from the recap summaries; no invented numbers, causes or
quotes; no number is drawn unless the recap gives one; generic diagrams are
labeled illustrative. Background that explains a term the recap uses must be
settled, general knowledge, and the run report lists every such claim.

## Explanation style
The video explains like one engineer at a whiteboard: plain words, one new idea
per sentence, and no term before its idea. The lead story climbs five steps:
the problem as a situation the viewer has been in, one everyday picture with
the same moving parts as the mechanism, the real thing swapped in part by part,
the limit of the picture, and a spoken so-what. Deep stories climb three:
problem, the real thing in plain words, so-what.

The picture is a teaching device and never a fact. Each picture part stands for
one real part named in the recap, the pairs and the limit are recorded in
`coverage.json` (`picture`), no number is drawn on the picture, and the
narration introduces it as a comparison. When no picture fits, the lead walks
through one concrete case with the recap's numbers and records
`picture: {none: <reason>}`. `check_coverage.py` rejects a lead without either.

The same script estimates pacing from the word count before any voice request
(3.6 s of padding per scene plus 2.5 words a second): sentences of at most 20
words, a cold open of 2 sentences and 16 words, at most 8 scenes (12 weekly),
the 100-140 s range (150-180 s weekly), and the lead and deep scene floors.

## Coverage
The video is the audio edition of the recap, not a separate edit. Recap
`highlights` are written in priority order and set the depth of each story:
the first is the lead (about 35 percent of the runtime, at least 35 s), the next
2 get a deep scene each, and the rest get one spoken line
each in a single quick scene. A highlight with no mechanism or number to
explain is swapped to the quick scene with a reason and the next one moves up.
At most 1 highlight and 1 category may be cut, each with a reason. The cold
open states the sharpest fact within 3 s, then the recap `intro`'s central
claim; each scene opens with a line tying it to the one before; the last scene
gives the intro's takeaway. The storyboard records tiers in `coverage.json`, and
`.agents/skills/video-common/scripts/check_coverage.py` must pass before voicing.

## Email
When the recap has a valid `video`, the daily email shows a "Watch the 2-minute
explainer" link under the "In 30 seconds" box. It points to
`/daily/<date>?utm_source=email&rid=<token>#video`: the page opens at the video
block and plays on click. The email never embeds the video. Recaps without a
video produce the same email as before.

## Craft rules
Hook-first opening (no title card), one lead story, diagrams built one part per
spoken sentence, visible magnitude for every number the recap gives, varied
layouts, and a closing takeaway. Owned by `.agents/skills/video-common/SKILL.md`.
