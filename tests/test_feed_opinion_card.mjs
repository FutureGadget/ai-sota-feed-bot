// Opinion cards (2026-12-03): an X post from a watched practitioner renders
// with the author's name and their curated credential line (2026-12-05), an "Opinion" badge (the kicker on a front-page lead),
// and its summary always under the headline. It never opens a brief, even on
// the front page, so its headline stays a plain link to the post.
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
  'SOURCE_NAMES', 'SOURCE_BIOS', 'SOURCE_ACRONYMS', 'GNEWS_SITE_TAIL_RE', 'MECHANICAL_WHY', 'SLOT_LABELS',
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

const opinion = {
  id: 'op1',
  type: 'opinion',
  source: 'x_thorstenball',
  publisher_name: 'Thorsten Ball (@thorstenball)',
  title: 'Hell yes!',
  url: 'https://x.com/thorstenball/status/2127762675665113136',
  summary_1line: 'Thorsten Ball urges developers to have agents prove their code correct before merging.',
  brief: 'A brief the card must ignore.',
};
const story = {
  id: 'n1',
  type: 'news',
  source: 'openai_blog',
  title: 'Shipping agents at scale',
  url: 'https://openai.com/index/agents',
  summary_1line: 'OpenAI describes how it runs agents in production.',
  brief: 'A brief that opens in place.',
};

const cardHtml = render('index.html');
const byline = (html) => /<span class="src"([^>]*)>([^<]*)<\/span>/.exec(html);

// In the list: author name with the handle as its tooltip, badge, summary.
const listCard = cardHtml(opinion, { rank: 7 });
assert.deepEqual(byline(listCard).slice(1), [' title="@thorstenball"', 'Thorsten Ball']);
assert.match(listCard, /<span class="badge">Opinion<\/span>/);
assert.match(listCard, /<p class="opinion-summary">Thorsten Ball urges developers/);
assert.doesNotMatch(listCard, /data-brief-toggle|card-brief/);
assert.match(listCard, /<h3><a href="https:\/\/x\.com\/thorstenball\/status\/2127762675665113136" target="_blank"[^>]* data-track="item-link"/);

// The author's credential follows the name, in the page's language, on opinions only.
assert.match(listCard, /Thorsten Ball<\/span> <span class="src-bio">Co-creator of the Amp coding agent<\/span> <span class="when">/);
assert.match(listCard, /<span class="card-byline has-bio">/);
assert.doesNotMatch(cardHtml({ ...opinion, source: 'x_unlisted' }, { rank: 7 }), /src-bio|has-bio/);
assert.doesNotMatch(cardHtml({ ...story, source: 'x_thorstenball' }, { rank: 7 }), /src-bio|has-bio/);
assert.match(render('ko/index.html')(opinion, { rank: 7 }), /<span class="src-bio">코딩 에이전트 Amp 공동 개발자<\/span>/);

// On the front page an opinion never carries the brief, beside the lead or as the lead.
// In the brief its summary is the card's why line, as on every brief story.
const second = cardHtml(opinion, { rank: 3, frontPage: 'second' });
assert.doesNotMatch(second, /data-brief-toggle|card-brief|brief-chev/);
assert.match(second, /<p class="why">Thorsten Ball urges developers/);
const lead = cardHtml(opinion, { rank: 1, frontPage: 'lead' });
assert.doesNotMatch(lead, /data-brief-toggle|card-brief/);
assert.match(lead, /<p class="fp-kicker">Opinion<\/p>/);
assert.match(lead, /<p class="why">Thorsten Ball urges developers/);
assert.doesNotMatch(lead, /<span class="badge">Opinion<\/span>/, 'the kicker already names it');

// A summary that only echoes the post is dropped, and nothing replaces it.
const bare = cardHtml({ ...opinion, summary_1line: 'Hell yes!', content_excerpt: 'Hell yes! Agents should prove their work before anyone merges it.' }, { rank: 1, frontPage: 'lead' });
assert.doesNotMatch(bare, /class="why"|opinion-summary/);
assert.doesNotMatch(cardHtml({ ...opinion, summary_1line: '' }, { rank: 4 }), /opinion-summary/);

// Without publisher_name the handle from the post URL stands in, never "X Thorstenball".
const unnamed = cardHtml({ ...opinion, publisher_name: '', url: 'https://x.com/HamelHusain/status/1' }, { rank: 5 });
assert.deepEqual(byline(unnamed).slice(1), ['', '@HamelHusain']);

// The five keep their brief; the rows of the brief carry no brief; a story
// outside the brief shows no summary.
const news = cardHtml(story, { rank: 2, frontPage: 'second' });
assert.match(news, /data-brief-toggle aria-controls="fp-brief-2"/);
assert.doesNotMatch(news, /opinion-summary/);
assert.match(news, /<p class="why">OpenAI describes how it runs agents/);
const row = cardHtml(story, { rank: 7, frontPage: 'row' });
assert.match(row, /<p class="why">OpenAI describes how it runs agents/);
assert.doesNotMatch(row, /data-brief-toggle|card-brief|fp-kicker/);
assert.doesNotMatch(cardHtml(story, { rank: 9 }), /opinion-summary|class="why"|<span class="badge">/);

// Translated editions use their own words for the badge and the kicker.
const koLead = render('ko/index.html')(opinion, { rank: 1, frontPage: 'lead' });
assert.match(koLead, /<p class="fp-kicker">오피니언<\/p>/);
assert.match(render('zh-tw/index.html')(opinion, { rank: 6 }), /<span class="badge">觀點<\/span>/);

console.log('feed opinion card OK');
