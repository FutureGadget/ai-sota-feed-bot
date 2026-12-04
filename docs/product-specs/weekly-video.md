# Weekly explainer video

A 150-180 s narrated video that explains how the week's stories connect, shown
on the weekly recap page and linked from the weekly email. It follows the daily
explainer (`daily-video.md`) and reuses its pipeline.

## Reader behavior
- `/weekly` and `/weekly/<week>` show a "Prefer to watch?" block after the
  intro and the focus widget, before the category list. The text recap stays
  first. The block is `<section id="video">`, so `/weekly/<week>#video` scrolls
  straight to it.
- The block is a YouTube thumbnail with a play button. Nothing loads from
  YouTube until the reader presses play, which swaps in a
  `youtube-nocookie.com` iframe.
- A recap without `video` renders exactly as before.
- The weekly email shows "Watch the weekly explainer" under the title when the
  recap has a valid `video`. It links to
  `/weekly/<week>?utm_source=email&rid=<token>#video`. The email never embeds
  the video, and emails without a video are unchanged.

## Data contract
`data/weekly/<week>.json` may contain `video: {youtube_id, title?, duration_s?}`.
`youtube_id` must be 11 characters of `A-Za-z0-9_-`; `validate_recap` rejects
anything else and the renderers ignore an invalid id. Only the id is stored. The
video file is never committed. The weekly index entries do not carry `video`.

## Production
`.agents/routines/weekly-video/` (skill `.agents/skills/weekly-video/`, shared
steps in `.agents/skills/video-common/`) runs Saturday 06:40 KST, 40 minutes
after the weekly recap routine. It uploads first and attaches `video` only after
the upload succeeds. A weekly video uses 7-10 scenes and follows the coverage rules below. Voice requests spread
across the Gemini TTS fallback chain, so one video may carry two voices. Setup
and failure handling: `docs/how-to/daily-video-routine.md`.

## Coverage
The video is the audio edition of the recap, not a separate edit. Recap
`highlights` are written in priority order and set the depth of each story:
the first is the lead (about 35 percent of the runtime, at least 45 s), the next
3 get a deep scene each, and the rest get one spoken line
each in a single quick scene. A highlight with no mechanism or number to
explain is swapped to the quick scene with a reason and the next one moves up.
At most 1 highlight and 1 category may be cut, each with a reason. The cold
open states the sharpest fact within 3 s, then the recap `intro`'s central
claim; each scene opens with a line tying it to the one before; the last scene
gives the intro's takeaway. The storyboard records tiers in `coverage.json`, and
`.agents/skills/video-common/scripts/check_coverage.py` must pass before voicing.

## Content rules
Same as the daily video, including its explanation style (`daily-video.md`):
news facts only from the recap summaries; no invented numbers, causes or
quotes; no number is drawn unless the recap gives one; generic diagrams are
labeled illustrative.
