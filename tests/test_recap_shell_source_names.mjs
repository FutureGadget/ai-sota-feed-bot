import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The /daily/<x> and /weekly/<x> fallback shells name each article's source the
// way every other page does, from the map render_home.py writes to
// web/source-names.json, and keep the slug for a source the map lacks.

const ROOT = new URL('../', import.meta.url);
const SOURCE_NAMES = JSON.parse(fs.readFileSync(new URL('web/source-names.json', ROOT), 'utf8'));

function element() {
  return {
    innerHTML: '', textContent: '', href: '', value: '',
    setAttribute() {}, getAttribute() { return null; }, addEventListener() {},
  };
}

const TOPICS = { mcp: { slug: 'mcp', title: 'Tools <standard>' } };

async function renderShell(page, recap) {
  const html = fs.readFileSync(new URL(`web/${page}`, ROOT), 'utf8');
  const script = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)]
    .map((m) => m[1])
    .find((body) => body.includes('async function run()'));
  assert.ok(script, `${page} has its recap script`);
  const elements = new Map();
  const document = {
    title: '',
    documentElement: element(),
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, element());
      return elements.get(id);
    },
    addEventListener() {},
    createElement: element,
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
  const json = (body) => ({ ok: true, status: 200, json: async () => body });
  const fetch = async (url) => {
    if (url === '/source-names.json') return json(SOURCE_NAMES);
    if (url === '/api/topics') return json({ nodes: TOPICS });
    if (url.startsWith('/api/daily') || url.startsWith('/api/weekly')) {
      return url.includes('list=1') ? json({ days: [], weeks: [] }) : json(recap);
    }
    return { ok: false, status: 404, json: async () => ({}) };
  };
  const location = new URL('https://www.llm-digest.com/daily/latest');
  const context = vm.createContext({
    document, fetch, URL, URLSearchParams, console,
    window: { location }, location,
    localStorage: { getItem() { return null; }, setItem() {} },
    matchMedia: () => ({ matches: false, addEventListener() {} }),
  });
  vm.runInContext(script, context);
  await new Promise((resolve) => setTimeout(resolve, 20));
  return document.getElementById('recap').innerHTML;
}

const articles = [
  { title: 'A', url: 'https://example.com/a', source: 'huggingface_blog', published: '2026-12-03T00:00:00Z' },
  { title: 'B', url: 'https://example.com/b', source: 'removed_source_slug', published: '2026-12-03T00:00:00Z' },
];

for (const [page, recap] of [
  ['daily.html', { date: '2026-12-03', title: 'Daily', categories: [{ name: 'News', slug: 'news', articles }] }],
  ['weekly.html', { week: '2026-W49', title: 'Weekly', categories: [{ name: 'News', slug: 'news', articles }] }],
]) {
  test(`${page} badges show source display names`, async () => {
    assert.equal(SOURCE_NAMES.huggingface_blog, 'Hugging Face Blog');
    const out = await renderShell(page, recap);
    assert.match(out, /<span class="badge">Hugging Face Blog<\/span>/);
    assert.doesNotMatch(out, />huggingface_blog</);
    assert.match(out, /<span class="badge">removed_source_slug<\/span>/);
  });
}

for (const [page, ids] of [['daily.html', { date: '2026-12-24' }], ['weekly.html', { week: '2026-W52' }]]) {
  test(`${page} shows a card's action and links each topic once per category`, async () => {
    const card = (n, fields) => ({ title: `T${n}`, url: `https://example.com/${n}`, source: 'openai_blog', ...fields });
    const html = await renderShell(page, {
      ...ids, title: 'T', intro: [], article_count: 3,
      categories: [{
        name: 'N', slug: 'n', summary: 'S',
        articles: [card(1, { do_this: 'Rotate <keys>.', topic: 'mcp' }), card(2, { topic: 'mcp' }), card(3, { topic: 'gone' })],
      }],
    });
    assert.match(html, /<strong>Do this:<\/strong> Rotate &lt;keys&gt;\./);
    assert.equal(html.split('class="art-topic"').length - 1, 1);
    assert.match(html, /href="\/topic\/mcp"[^>]*>Tools &lt;standard&gt;<\/a>/);
  });
}
