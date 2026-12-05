---
name: video-common
description: Shared pipeline for the ai-sota-feed-bot explainer videos (daily-video and weekly-video). Owns the scripts and reference animation for target picking, Gemini TTS with model fallback, timing, HTML-to-MP4 rendering, YouTube upload, and attaching the video id to a recap. Not run on its own; the kind-specific skills point here.
---

This is the shared contract for `daily-video` and `weekly-video`. The kind
skill sets the values below; this file owns every step that is the same.

| Value | daily | weekly |
|---|---|---|
| `<kind>` | `daily` | `weekly` |
| `<key>` | `YYYY-MM-DD` | `YYYY-Www` |
| Source | `data/daily/<key>.json` | `data/weekly/<key>.json` |
| Work dir | `build/daily-video/<key>/` | `build/weekly-video/<key>/` |

Scripts live in `scripts/` next to this file; the reference animation is in
`reference/`. Work in the work dir (gitignored). Do not edit `pipeline/`, other
`data/` files, or `.github/`. The video file is never committed: only its
YouTube id goes into the recap JSON.

## 1. Pick the target

```bash
python .agents/skills/video-common/scripts/video_target.py --kind <kind>
```

Stop when it prints `"due": false`. Otherwise use its `id` as `<key>`.

## 2. Storyboard rules

Read `intro`, `highlights` and every category `summary` before choosing
anything.

Write for a working engineer who has not followed this topic. After the video
they can explain the lead story to a colleague in two sentences.

### Coverage

- The video is the recap's audio edition. Its through-line is the `intro`:
  scene 1 sets up the intro's central claim, and the last scene's takeaway is
  the intro's closing takeaway, in the viewer's terms.
- Highlights are in priority order. Give each a tier:
  - `lead`: the first highlight. One scene, about 35 percent of the runtime.
  - `deep`: the next highlights, as many as the kind skill sets. One scene
    each.
  - `quick`: every remaining highlight, one spoken sentence each, together in one
    "also today" / "also this week" scene before the last scene.
- A lead or deep scene needs a mechanism, comparison or number in the recap
  summaries. When a highlight has none, mark it `"tier":"quick","swap":"<reason>"`
  and promote the next highlight. Never pad a deep scene.
- Every highlight appears. Cut at most 1, with a reason.
- Every category appears in at least one scene; the quick scene counts. Cut at
  most 1, with a reason.
- Write `coverage.json` next to `narration.json` before step 3 and run the
  check there (step 3). Format:
  `{"highlights":[{"i":0,"scene":"s2","tier":"lead","picture":{"image":"<the everyday comparison>","maps":[["<picture part>","<real part>"],["<picture part>","<real part>"]],"limit":"<where the picture stops matching>"}},{"i":1,"scene":"s3","tier":"deep"},{"i":2,"scene":"s5","tier":"quick","swap":"<reason>"},{"i":4,"cut":"<reason>"}],"categories":[{"slug":"<slug>","scene":"s4"}]}`
  with `i` the index in `highlights`. A lead with no fitting picture carries
  `"picture":{"none":"<reason>"}`.

### Explain

- Teach one idea per lead or deep story: the mechanism that makes it news. Cut
  every other detail of that story.
- A launch is explained by what changes for the builder: a price, a limit, a
  capability, a decision.
- Deep stories each teach a different mechanism: a price, a tradeoff, a
  workflow.
- The lead scene climbs five steps in order, one to three sentences each:
  1. Problem: what goes wrong today, or what the viewer relies on that is
     about to change, as a situation they have been in. Open with the question
     they would ask.
  2. Picture: one everyday comparison with the same moving parts as the
     mechanism (a restaurant buzzer, a parcel locker, a fire alarm).
  3. Real thing: swap each part of the picture for the real part, one part per
     sentence.
  4. Limit: where the picture stops matching, or what is not known yet. Then
     the doubt the viewer has next ("So why not just ...?"), answered from the
     recap. The two may share a sentence.
  5. So-what.
- A deep scene climbs three steps: problem, the real thing in plain words,
  so-what. Add a picture only when one sentence carries it.
- A so-what is one consequence phrased as "so you can ..." or "watch out if
  ...".
- In lead and deep scenes, one new idea per sentence. A sentence uses only
  ideas this video has already introduced. The opening tie may share a sentence
  with the problem.
- A term is a word an engineer outside this field would not know (honeytoken,
  KV cache). Words every engineer uses (API, cache, prompt) are not terms. Say
  the idea in everyday words first, then name the term ("Engineers call that a
  honeytoken."). Replace any term the scene does not explain with plain words.
  At most 2 new terms in the lead and 1 in a deep scene.
- When no picture fits, walk through one concrete case with the recap's own
  numbers instead. Never force a picture.

### Truth

- News facts come only from the recap's `intro`, `highlights` and summaries,
  never from article titles. Derived arithmetic is fine.
  Never invent numbers, causes or quotes. Keep the recap's hedges ("says",
  "reported", "plans to").
- Simplify by leaving detail out, never by changing what happens.
- A picture is an explanation, not a fact. Introduce it as one ("Picture ...",
  "It works like ...").
- Every part of the picture stands for one real part named in the recap and
  behaves the same way. Record the pairs in `coverage.json` `picture.maps`.
  Drop a picture part that has no real counterpart.
- No number goes on the picture. Numbers belong to the real thing.
- Never mention "the recap" in narration or on screen. Say what is not known
  yet.
- Background that explains a term the recap uses (what a cache is) must be
  settled, general knowledge. When unsure, cut the term. List every background
  claim in the report.
- If no number is given, do not draw one. Label any diagram that is a generic
  illustration as illustrative.

### Narration

- Spoken, second person, with contractions: one engineer explaining to another
  at a whiteboard. Plain and blunt. No hype words.
- At most 20 words per sentence, ending in a period or a question mark. No
  colons or semicolons. Lead scene 8-11 sentences, deep scenes 3-5, the quick
  scene one sentence per highlight, other scenes 1-2. Aim for about 11 words a
  sentence.
- `check_coverage.py` estimates the runtime from the word count before any
  voice request. Cut words until it passes.
- Open each lead and deep story with a concrete image or a question, not
  "<Company> announced". Write numbers as words, except inside a product or
  model name (GPT-6.1), and acronyms as they are written (API). Outside the
  quick scene, never read a list aloud.
- Scene 1 is a cold open: two sentences, at most 16 words. The first is the
  sharpest fact from the lead or a deep story, with its number when one fits.
  The second is the intro's central claim, or what the fact means
  for the viewer when the claim would repeat it. No "here is what happened"
  opener.
- Thread the scenes. Each lead and deep scene opens with a short line or clause
  that ties it to the scene before, following the intro's argument ("That is
  the promise. Here is where it breaks."). The quick scene opens with "Also
  today" or "Also this week".
- Speak every so-what; do not leave it on screen only.
- The last scene gives the intro's takeaway as one sentence for the viewer. The
  narration ends on the takeaway, not the URL.
- Write `narration.json`: `[{"id":"s1","text":"..."}]`.

### Screen

- The kicker and headline open each scene. Build every diagram one part per
  spoken sentence. Time each part with `beat('<scene id>', k)` from the
  reference, the moment sentence `k` starts. No diagram part appears before its
  sentence. Parts that share a sentence appear in spoken order, staggered from
  its beat.
- In the lead, draw the picture and the real thing in the same positions. Draw
  each picture part with `swap()` from the reference and turn it into its real
  part as that sentence is spoken. Give each picture part a simple drawn shape
  through `swap()`'s `icon` (a book, a door, a bell), not a label alone. Mark
  the picture with `tag('PICTURE', ...)`.
- One hero moment: starting with the last swap, the lead's real mechanism runs
  end to end for about 5 s. No on-screen text is added during it; captions
  continue.
- Draw each so-what with `sowhat()` from the reference at y=520, 0.4 s after
  its sentence starts. Keep diagrams and notes above y=490 so the band and
  captions never overlap them. Keep dashed routes and labels clear of the band.
- The quick scene shows one row per highlight, revealed as its line is spoken.
  No so-what band.
- Make magnitude visible. Count up every number the recap gives for a lead or
  deep story. When the recap gives a second number or one can be derived, pair
  them as a comparison bar or ratio with the arithmetic on screen.
- Vary the layout. No two adjacent scenes share one. Rotate big-number
  count-up, before/after split, flow diagram with a highlighted failing step,
  ranked bars, layer stack, timeline. One red packet or cursor travels through
  every scene as a through-line.
- Pacing: a visual change at least every 3 s, a wipe or cut on each scene
  boundary. The first and last 5 s are the most dynamic.
- Scene 1 is not a title card. The brand is a small corner mark.
- The last scene shows the takeaway, then at most three one-line bullets, then
  `llm-digest.com`.
- Look: light broadsheet. Paper `#f4efe4`, ink `#15120f`, one red `#c4271c`,
  Georgia serif headlines, kinetic headlines, staggered reveals, smooth
  easing, wipe transitions, flow diagrams, side-by-side comparisons, animated
  bars and count-ups, on-screen captions.
- Keep notes and diagrams above y=590 in scenes without a so-what band
  (captions use the bottom 130 px). `caption()` in the reference splits each
  sentence into chunks of at most 2 balanced lines.

### Reject the storyboard if

`check_coverage.py` fails; scene 1 is a title card; the lead skips a step; a
term is spoken before its idea; a picture part has no real counterpart or
carries a number; two adjacent scenes share a layout; a lead or deep scene has
no spoken so-what; a lead or deep scene opens without a tie to the one
before; a number stands alone when the recap gives its comparison.

## 3. Voice

```bash
python .agents/skills/video-common/scripts/check_coverage.py --kind <kind> --id <key> \
  --narration narration.json --coverage coverage.json   # tiers, picture, pacing for <kind>
python .agents/skills/video-common/scripts/gemini_tts.py narration.json clips --voice Kore
python .agents/skills/video-common/scripts/assemble.py timing narration.json clips
```

- One request per scene. Clips already saved are skipped, so a rerun resumes.
- Each model allows 3 requests per minute and 10 per day. The script tries
  `gemini-3.8-flash-tts`, `gemini-3.1-flash-tts-preview`,
  `gemini-3.8-flash-lite-tts`, then `gemini-2.5-flash-preview-tts`, moving to
  the next on a per-day 429. This pools the four daily quotas, so a run may
  use more than 10 scenes. Do not pass `--model` unless pinning one. Report
  which model voiced each clip.
- Stop and report only when every model is out of quota.
- Do not add a style or instruction prefix to the text: it is spoken aloud.
- Gemini authentication is handled outside the skill: send requests without
  credentials and never look for or create keys. If a script fails with an
  authentication error, stop and report it. Do not publish a silent video.
- Heed any `WARNING` from `assemble.py timing`: regenerate nothing blindly,
  every request spends quota. Report it instead.

## 4. Animation

Start from `reference/example-animation.html` (copy to `index.html`) and
`reference/capture.cjs`. Replace every scene function and the chrome text with
this recap's content. `reference/example-narration.json` and
`reference/example-coverage.json` are the storyboard that example animates.
Copy the form, never its picture, layouts or wording. Keep the contract: `render(t)` is a pure function of
time, scene boundaries come from `timing.json` injected as `window.__TIMING__`,
and the captions come from the narration text.

Setup if missing: `ffmpeg`, then `npm i playwright-core` (run it inside the
work dir) and a Chromium (`npx playwright-core install chromium-headless-shell`,
or set `PW_CHROMIUM` to an installed browser). Check that a serif font renders.

```bash
node capture.cjs stills 0.45,0.9,0.99            # three stills per scene into stills/
node capture.cjs stills 0.2,0.3,0.55,0.7 <lead id>  # the lead's steps
```

Read the stills. Fix overflow and orphan words by shortening on-screen text.
The narration is fixed once voiced.

## 5. Render

```bash
node capture.cjs frames
python .agents/skills/video-common/scripts/assemble.py encode frames explainer-<key>.mp4
```

Check the duration against the kind's range and that the file plays
(`ffprobe`).

## 6. Publish

```bash
python .agents/skills/video-common/scripts/youtube_upload.py explainer-<key>.mp4 \
  --title "<kind title>" --description "<first sentence of the recap intro>. Full recap: <page url>" \
  --privacy unlisted
python .agents/skills/video-common/scripts/attach_video.py --kind <kind> --id <key> \
  --youtube-id <id> --title "<kind title>" --duration-s <seconds>
```

- Run `attach_video.py` only after the upload succeeds. On upload failure,
  change nothing under `data/` or `web/` and report the error.
- `youtube_upload.py` reads its credentials from the environment itself. Never
  print or log them. If the upload fails with an authentication error, stop and
  report it.
- `attach_video.py` rebuilds pages beyond the ones to stage. Stage only the
  paths the routine names, and restore any other file it changed with
  `git checkout -- <path>`. Never stage anything under `build/`.

## Report

Target key, the tier of each highlight, swaps and cuts with reasons, categories
cut and why, the lead's picture with its pairs and limit (or why it has none),
every background claim, TTS requests used (and which model voiced each clip),
video duration, YouTube URL, validation result, and any claim you were unsure
about.
