// Video cards (2026-12-05): a YouTube item shows the video's still beside its
// headline, or full width above it as the front-page lead. The still is a
// pointer-only duplicate of the headline link and carries the same tracking.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';
import { uiRuntime } from './ui_runtime.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

function grab(html, name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `missing ${name}`);
  let depth = 0;
  // The body opens after the parameter list, which may destructure with braces.
  for (let k = html.indexOf(') {\n', start) + 2; k < html.length; k++) {
    if (html[k] === '{') depth++;
    else if (html[k] === '}' && --depth === 0) return html.slice(start, k + 1);
  }
  throw new Error(`unterminated ${name}`);
}

function grabConst(html, name) {
  const start = html.indexOf(`const ${name} = `);
  assert.ok(start >= 0, `missing const ${name}`);
  return html.slice(start, html.indexOf(';\n', start) + 1);
}

const PURE = [
  'esc', 'safeUrl', 'itemKey', 'cleanText', 'looksLikeKeywordList', 'itemUrlHost', 'isNewsGoogleHost',
  'trimGnewsSiteTail', 'suffixPatterns', 'trimTitleSuffix', 'sourceDisplayName', 'isOpinionItem', 'opinionAuthor',
  'cardSourceLabel', 'isMechanicalWhy', 'whyItMattersText', 'rankedBecauseText', 'normalizeEcho', 'stripVersionTokens',
  'echoesTitle', 'cleanReleaseSummary', 'isGenericReleaseNotes', 'stripExcerptDebris', 'leadExcerpt',
  'languageMarks', 'titleWithChevronHtml', 'youtubeVideoId', 'cardHtml',
];
const CONSTS = [
  'SOURCE_NAMES', 'SOURCE_ACRONYMS', 'GNEWS_SITE_TAIL_RE', 'MECHANICAL_WHY', 'SLOT_LABELS',
  'FRONT_PAGE_CATEGORY_LABELS', 'TYPE_BADGE_LABELS', 'FEEDBACK_THANKS', 'YOUTUBE_ID_RE',
];

function render(page) {
  const html = fs.readFileSync(path.join(ROOT, 'web', page), 'utf8');
  const context = vm.createContext({ location: { origin: 'https://www.llm-digest.com', pathname: '/' }, URL });
  vm.runInContext(uiRuntime(html), context);
  vm.runInContext(`
    const suffixPatternCache = new Map();
    const openBriefKeys = new Set();
    const feedbackState = {};
    const FEEDBACK_SIGNALS = [];
    const fmtCardDate = () => '2h ago';
    const fmtWatchDuration = () => '';
    const isNewSinceLastVisit = () => false;
    const storylineForItem = () => null;
    const isItemSaved = () => false;
    const isItemHidden = () => false;
    ${CONSTS.map((name) => grabConst(html, name)).join('\n')}
    ${PURE.map((name) => grab(html, name)).join('\n')}
    globalThis.cardHtml = cardHtml;
  `, context);
  return context.cardHtml;
}

const video = {
  id: 'v1',
  type: 'video',
  slot: 'video_watch',
  source: 'yt_ai_native_dev',
  publisher_name: 'AI Native Dev',
  title: 'Security in GitHub Agentic Workflows',
  url: 'https://youtu.be/bDeg7BJWVFU',
  duration_s: 1800,
};
const thumb = (html) => /<a class="card-thumb"([^>]*)><img ([^>]*)><\/a>/.exec(html);

const cardHtml = render('index.html');

const listCard = cardHtml(video, { rank: 11, runId: 'r1' });
assert.match(listCard, /<article class="has-thumb" data-item-key=/);
const [, link, img] = thumb(listCard);
assert.match(link, / href="https:\/\/youtu\.be\/bDeg7BJWVFU" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true"/);
assert.match(link, / data-track="item-link" data-item-id="[^"]+" data-source="yt_ai_native_dev" data-rank="11" data-run-id="r1"/);
assert.equal(img, 'src="https://i.ytimg.com/vi/bDeg7BJWVFU/mqdefault.jpg" alt="" width="320" height="180" loading="lazy" decoding="async"');

// The lead asks for the HD still, eagerly, with the still every video has as its fallback.
const lead = cardHtml(video, { rank: 1, frontPage: 'lead' });
assert.match(lead, /<article class="has-thumb fp-lead"/);
assert.equal(thumb(lead)[2], 'src="https://i.ytimg.com/vi/bDeg7BJWVFU/hq720.jpg" data-fallback-src="https://i.ytimg.com/vi/bDeg7BJWVFU/hqdefault.jpg" alt="" width="1280" height="720" decoding="async"');

// Any link that names one video gets its still; anything else gets none.
for (const url of [
  'https://www.youtube.com/watch?v=bDeg7BJWVFU',
  'https://youtube.com/watch?feature=share&v=bDeg7BJWVFU',
  'https://m.youtube.com/shorts/bDeg7BJWVFU',
  'https://www.youtube.com/live/bDeg7BJWVFU?si=x',
]) {
  assert.match(cardHtml({ ...video, url }, { rank: 2 }), /\/vi\/bDeg7BJWVFU\/mqdefault\.jpg/, url);
}
for (const url of [
  'https://www.youtube.com/watch',
  'https://www.youtube.com/@AINativeDev',
  'https://youtu.be/bDeg7BJWVFUx',
  'https://udia.ca/posts/2026/12/youtube-lastfm-scrobbler/',
  'https://example.com/?u=https://youtu.be/bDeg7BJWVFU',
]) {
  const html = cardHtml({ ...video, type: 'news', url }, { rank: 2 });
  assert.doesNotMatch(html, /card-thumb|has-thumb/, url);
}

// Every edition renders the same still.
assert.match(render('ko/index.html')(video, { rank: 3 }), /\/vi\/bDeg7BJWVFU\/mqdefault\.jpg/);

console.log('feed video card OK');
