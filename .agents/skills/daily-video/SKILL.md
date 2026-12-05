---
name: daily-video
description: Make and publish the 100-140 s narrated explainer video for the newest daily recap of ai-sota-feed-bot. Builds a deterministic HTML animation from data/daily/<date>.json, voices it with Gemini TTS, renders an MP4, uploads it to YouTube, and records the video id on the recap so /daily shows it. Use this when running the daily video routine.
---

You make one explainer video per daily recap. Viewers must be able to explain
the lead story to a colleague and know what the other stories change.

Follow `.agents/skills/video-common/SKILL.md` for every step, with
`<kind>` = `daily` and `<key>` = the recap date. These values apply:

- Source: `data/daily/<date>.json` only. Work dir: `build/daily-video/<date>/`.
- Stories: tiers per `video-common` step 2. Deep scenes: 2.
- Scenes: 6-8: cold open, lead, 2 deep, quick, close. Add a scene only to split
  a quick scene of more than 4 highlights.
- Duration: 100-140 s. Lead scene floor: 35 s.
- YouTube title: `LLM Digest Daily Explainer - <Mon D, YYYY>`. Attach title:
  `LLM Digest Daily Explainer: <Mon D, YYYY>`.
- Page url in the description: `https://www.llm-digest.com/daily/<date>`.
