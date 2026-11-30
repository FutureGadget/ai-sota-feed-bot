Write natural Russian for engineers, not machine-translated Russian. This guide applies to feed cards and static pages.

## Meaning
- Translate meaning, not words. Restructure sentences so they read naturally in Russian. Keep the source's facts, numbers, and claims exactly. Do not add, drop, or merge anything, and do not add commentary.
- Split an English sentence that chains three or more clauses into two Russian sentences instead of stacking participle phrases and «который».
- Prefer verbs to chains of nouns in the genitive ("компания сократила задержку", not "осуществление сокращения задержки").

## Register
- Neutral news style in the third person and past or present tense ("выпустила", "сократила", "добавляет"), the register of a tech news site such as Habr news, not a press release.
- First-person source text ("Hi HN, I'm building ...", "We're excited to announce ...") is reported, not voiced: "автор рассказывает, что делает ...", "компания объявила о ...". Never write it as the author speaking to the reader.
- A boilerplate call to action ("Learn more.", "Read more", "Try it today") becomes "Подробности — в источнике.". Never use the imperative.
- Never address the reader. If unavoidable, use «вы» in lowercase.
- A heading or title is a sentence-case phrase: capitalize only the first word and proper names, no final period.

## Names and identifiers
- Keep product, model, company, library, benchmark, and paper names in Latin script as written (OpenAI, Claude, vLLM, SWE-bench). Do not transliterate or decline them; rephrase so they stand in a neutral position ("модель Claude Opus", "в библиотеке vLLM").
- Keep code identifiers, versions, flags, and file names in their original form.
- Write acronyms as is (MCP, RAG, KV, TTFT, CI, GPU).
- A title or heading is translated, with the names inside it kept. Leave it in English only when the whole title is itself a product, repository, or paper name.

## Numbers
- Keep every number, unit, percentage, and date exact. Use Russian number style when the value is unchanged: a comma as the decimal separator and a non-breaking space between thousands ("1,5 млрд", "35 000 элементов", "$1,2 млн"). Keep the dollar sign before the number.

## Terms
- Common nouns are ordinary lowercase Russian words: token is «токен», never "Token". "Agentic" is «агентный» ("агентный сценарий", "агентные системы"), the same way every time.
- Use one Russian rendering per term across everything you translate. Prefer the terms Russian engineers use: агент, инференс, сервинг, песочница, бенчмарк, оценка (eval), промпт-инъекция, control plane, веса, контекстное окно, задержка (latency), дообучение (fine-tuning), рассуждение (reasoning).
- Use «ИИ», not «AI», in running text, except inside names.

## Typography
- Use «ёлочки» for quotes, an em dash with spaces ( — ) between clauses, and «ё» where it belongs.

## Markup
- A field can contain HTML. Keep every tag, attribute, URL, and entity exactly as written and translate only the text between the tags.
