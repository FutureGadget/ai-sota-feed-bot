// Front-page briefs (2026-12-03): a plain headline click opens the brief in
// place and is sent as `brief_open`, never as `click`, because auto_tune.py
// turns `click` into per-source CTR. The headline's chevron must stay on the
// line of the last word in every language.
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

const sent = [];
const { captureEvents, trackItemLink } = new Function(
  'posthogCapture',
  ['captureEvents', 'trackItemLink'].map(grab).join('\n') + '\nreturn { captureEvents, trackItemLink };'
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

console.log('feed front-page brief OK');
