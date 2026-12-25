---
name: recap-translation
description: Write one localized version (Korean, Russian, Traditional Chinese, or any other non-English entry in config/locales.json) of a daily or weekly recap from the English recap JSON, as the data/i18n/<locale> artifact the /<locale>/ recap pages and that language's email digest read. Run it once per localized language as a step of the daily-summary and weekly-summary skills, right after the English recap is written.
---

You translate the recap you just wrote into one language. The result is the
`/<locale>/daily/<id>` or `/<locale>/weekly/<id>` page and the body of that
language's email digest, so it must read as natural prose written for
engineers in that language, not as a machine translation.

## Inputs
- `kind`: `daily` or `weekly`; `id`: the recap id (`YYYY-MM-DD` or `YYYY-Www`).
- `locale`: a non-default code from `config/locales.json` (`ko`, `ru`, `zh-tw`).
- The English recap `data/<kind>/<id>.json` — the only source. Do not read or
  reuse any existing file under `data/i18n/`.

## Steps
1. Read the language's style guide, `config/translation/<locale>.md`. It is the
   same guide the feed translator uses; follow it for register, names,
   numbers, and terms.
2. Export the fields to translate:
   ```bash
   python pipeline/recap_i18n.py skeleton --kind <kind> --id <id> --locale <locale> --output /tmp/recap-<locale>.json
   ```
3. Edit `/tmp/recap-<locale>.json`: replace every English string. Keep the
   keys, the category and article order, and every `url` exactly.
4. Write and validate:
   ```bash
   python pipeline/recap_i18n.py write --kind <kind> --id <id> --locale <locale> --input /tmp/recap-<locale>.json --model "<your model id>"
   ```
   Fix every `RECAP_I18N_INVALID` line and re-run until `RECAP_I18N_OK`. The
   recap skill's index rebuild then renders the `/<locale>/` page.

## Rules for every language
- Translate meaning, not words; keep the English recap's facts, numbers, and
  claims exactly. Do not add, drop, merge, or reorder anything. Do not add
  commentary.
- Use one rendering per term for the whole recap.
- `description`: one sentence, 160 characters or fewer.
- Article `title`: translate it, keeping names inside. Leave it in English only
  when the title is itself a product, repository, or paper name.
- `do_this`: translate it as an instruction in the register the language's
  section names. Keep versions, commands, and flags as written. Only an article
  whose English version has a `do_this` carries one.
- The validator enforces the length caps in `config/locales.json` (`recap`).

## Korean (`ko`)
- Register: concise news style ending in `-다` (e.g. "공개했다", "줄였다").
  `highlights` may end in a noun phrase or `-다`. No `-습니다`, no `-요`.
  `do_this` ends in a noun phrase or `-기` (e.g. "업그레이드 전에 2.1.3으로 고정하기").
- `title`: 40 characters or fewer, as `<M>월 <D>일 AI 데일리: <headline>` or
  `<M>월 <D>–<D>일 AI 위클리: <headline>` (e.g. "11월 18일 AI 데일리: 에이전트
  보안, 세 곳에서 동시에 뚫렸다"). No year; the page shows the full date.
- Keep each `highlights` item to 100 characters or fewer and each category
  `name` to 40. Split an English sentence that chains three or more clauses
  into two Korean sentences instead of linking them with -고/-며.

## Russian (`ru`)
- Register: neutral tech-news style, third person, no address to the reader.
  `highlights` are full sentences. `do_this` starts with an infinitive
  ("Закрепить версию 2.1.3 до обновления").
- `title`: `ИИ за день, <D> <месяц в родительном падеже>: <headline>` or
  `ИИ за неделю, <D>–<D> <месяца>: <headline>` (e.g. "ИИ за день, 18 ноября:
  безопасность агентов пробили в трёх местах сразу"). Sentence case, no year,
  no final period.
- Keep names in Latin script and undeclined; rephrase around them ("модель
  Gemini 4 Neon", "в библиотеке vLLM").

## Traditional Chinese, Taiwan (`zh-tw`)
- Traditional characters and Taiwan vocabulary only (程式, 軟體, 網路, 資料,
  預設, 支援); never Simplified characters or mainland terms. Full-width
  punctuation, 「」 quotes, a half-width space between Chinese and Latin or
  digits.
- Register: concise tech-news style (iThome, 科技新報), third person, no
  addressing the reader. `do_this` starts with a verb and has no subject
  (「升級前先固定在 2.1.3」).
- `title`: 40 characters or fewer, as `<M>月<D>日 AI 每日回顧：<headline>` or
  `<M>月<D>–<D>日 AI 每週回顧：<headline>` (e.g. 「11月29日 AI 每日回顧：代理
  有了自己的計費表」). No year.
- Keep each `highlights` item to 90 characters or fewer and each category
  `name` to 30.
