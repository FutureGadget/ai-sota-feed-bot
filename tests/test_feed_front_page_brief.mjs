// Front-page briefs (2026-12-03): a plain headline click opens the brief in
// place and is sent as `brief_open`, never as `click`, because auto_tune.py
// turns `click` into per-source CTR. The headline's chevron must stay on the
// line of the last word in every language. Since 2026-12-13 a "Summary" cue
// rides before the chevron, and closing a brief, or leaving the page with it
// open, sends `brief_close` with how long it was open.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');

function grab(name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `missing ${name} in web/index.html`);
  let depth = 0;
  for (let k = html.indexOf('{', start); k < html.length; k++) {
    if (html[k] === '{') depth++;
    else if (html[k] === '}' && --depth === 0) return html.slice(start, k + 1);
  }
  throw new Error(`unterminated ${name}`);
}

const titleWithChevronHtml = new Function(
  ['esc', 'titleWithChevronHtml'].map(grab).join('\n') + '\nreturn titleWithChevronHtml;'
)();
const tail = (html) => /<span class="brief-tail">(.*?)<span class="brief-chev"/.exec(html)?.[1];

assert.equal(tail(titleWithChevronHtml('How we ship terabyte LLM models 50x faster')), 'faster');
assert.ok(titleWithChevronHtml('How we ship terabyte LLM models 50x faster').startsWith('How we ship terabyte LLM models 50x '));
assert.equal(tail(titleWithChevronHtml('테라바이트급 LLM 모델을 50배 빠르게 배포한 방법')), '방법');
// A title with no spaces glues only its last two characters, so the rest still wraps.
assert.equal(tail(titleWithChevronHtml('以追蹤比對實現代理式系統的可操作診斷與改進')), '改進');
assert.equal(tail(titleWithChevronHtml('Release 🚀🚀🚀🚀🚀🚀🚀🚀🚀🚀🚀🚀🚀')), '🚀🚀');
assert.equal(
  titleWithChevronHtml('Tools <b> & "agents"'),
  'Tools &lt;b&gt; &amp; <span class="brief-tail">&quot;agents&quot;<span class="brief-chev" aria-hidden="true"></span></span>'
);

// The cue sits in the same unbreakable run, before the chevron, hidden from
// screen readers so the link's name stays the headline.
assert.equal(
  titleWithChevronHtml('Agents ship faster', 'Summary'),
  'Agents ship <span class="brief-tail">faster<span class="brief-cue" aria-hidden="true">Summary<span class="brief-chev" aria-hidden="true"></span></span></span>'
);
assert.equal(
  titleWithChevronHtml('a', '<요약>'),
  '<span class="brief-tail">a<span class="brief-cue" aria-hidden="true">&lt;요약&gt;<span class="brief-chev" aria-hidden="true"></span></span></span>'
);
for (const code of ['en', 'ko', 'ru', 'zh-tw']) {
  const strings = JSON.parse(fs.readFileSync(path.join(ROOT, 'config', 'ui', `${code}.json`), 'utf8'));
  assert.ok(String(strings['card.briefCue'] || '').trim(), `config/ui/${code}.json lacks card.briefCue`);
}

const sent = [];
const trackItemLink = new Function(
  'posthogCapture',
  ['itemLinkFields', 'trackItemLink'].map(grab).join('\n') + '\nreturn trackItemLink;'
)((event, props) => sent.push({ event, props }));
const link = {
  dataset: { itemId: 'a1', title: 'T', source: 'openai_blog', rank: '2', runId: 'r1' },
  getAttribute: (name) => (name === 'href' ? 'https://example.com/a' : null),
};

trackItemLink(link, 'brief_open');
trackItemLink(link, 'click');
assert.deepEqual(sent.map((s) => s.event), ['brief_open', 'click']);
assert.deepEqual(sent[0].props, sent[1].props);
assert.deepEqual(sent[0].props, { item_id: 'a1', source: 'openai_blog', rank_position: 2, run_id: 'r1', url: 'https://example.com/a' });


// brief_close: opening then closing a brief sends its open time once; leaving
// the page counts as closing, and the time away is not counted.
let now = 1000;
const closeSent = [];
const briefApi = new Function(
  'posthogCapture', 'performance',
  'const briefOpenedAt = new Map();\n'
    + ['itemLinkFields', 'trackItemLink', 'sendBriefClose', 'trackBriefToggle', 'closeBriefsOnLeave'].map(grab).join('\n')
    + '\nreturn { trackBriefToggle, closeBriefsOnLeave, briefOpenedAt };'
)((event, props) => closeSent.push({ event, props }), { now: () => now });
const briefLink = { ...link, closest: () => ({ dataset: { itemKey: 'a1' } }) };

briefApi.trackBriefToggle(briefLink, true);
now = 4200;
briefApi.trackBriefToggle(briefLink, false);
briefApi.trackBriefToggle(briefLink, false);
assert.deepEqual(closeSent.map((s) => s.event), ['brief_open', 'brief_close']);
assert.equal(closeSent[1].props.open_ms, 3200);
assert.equal(closeSent[1].props.closed_by, 'reader');
assert.equal(closeSent[1].props.item_id, 'a1');

briefApi.trackBriefToggle(briefLink, true);
now = 5200;
briefApi.closeBriefsOnLeave();
briefApi.closeBriefsOnLeave();
assert.deepEqual(closeSent.slice(2).map((s) => [s.event, s.props.open_ms, s.props.closed_by]), [
  ['brief_open', undefined, undefined],
  ['brief_close', 1000, 'leave'],
]);

console.log('feed front-page brief OK');
