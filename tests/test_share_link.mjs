// The short share link /s/<sid>: the feed hands every card its sid, the
// deploy builds a sid-keyed index, and the Worker routes /s/<sid> to the share
// handler, which resolves it exactly as /s?u=<url> does.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

import { GET as feedGET } from '../api/feed.js';
import { GET as shareGET } from '../api/share.js';
import { storySid } from '../lib/story-sid.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

const WITH_PAGE = { url: 'https://example.test/has-a-story-page', title: 'Story with a page', source: 'openai_blog' };
const FEED_ONLY = {
  url: 'https://example.test/feed-only/',
  title: 'Feed-only story about agent evals',
  summary_1line: 'A measured result on agent evals.',
  source: 'hackernews_ai',
};
const UNKNOWN_SID = 'deadbeefdeadbeef';

function writeJson(file, payload) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(payload));
}

function dataTree(t) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'share-link-'));
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }));
  writeJson(path.join(tmp, 'data', 'processed', 'latest.json'), [
    { ...WITH_PAGE, published: new Date().toISOString() },
    { ...FEED_ONLY, published: new Date().toISOString() },
  ]);
  writeJson(path.join(tmp, 'data', 'stories', 'index.json'), { [storySid(WITH_PAGE.url)]: { title: WITH_PAGE.title } });
  return tmp;
}

function inDir(t, dir) {
  const old = process.cwd();
  process.chdir(dir);
  t.after(() => process.chdir(old));
}

async function share(pathAndQuery) {
  return shareGET(new Request(`https://www.llm-digest.com${pathAndQuery}`));
}

function redirectOf(html) {
  return JSON.parse(html.match(/window\.location\.replace\((.*?)\);/)[1]);
}

async function assertShareCases() {
  const page = await share(`/s/${storySid(WITH_PAGE.url)}`);
  assert.equal(page.status, 302);
  assert.equal(page.headers.get('Location'), `/story/${storySid(WITH_PAGE.url)}?utm_source=share&utm_medium=social`);

  const feedOnlySid = storySid(FEED_ONLY.url);
  const short = await share(`/s/${feedOnlySid}`);
  assert.equal(short.status, 200);
  const shortHtml = await short.text();
  assert.match(shortHtml, /<meta property="og:title" content="Feed-only story about agent evals" \/>/);
  assert.match(shortHtml, new RegExp(`<link rel="canonical" href="https://www.llm-digest.com/s/${feedOnlySid}" />`));
  assert.equal(redirectOf(shortHtml), `/?item=${encodeURIComponent(FEED_ONLY.url)}&utm_source=share&utm_medium=social`);

  // A link shared before the short form finds the same story.
  const long = await share(`/s?u=${encodeURIComponent('https://example.test/feed-only')}`);
  const longHtml = await long.text();
  assert.match(longHtml, /<meta property="og:title" content="Feed-only story about agent evals" \/>/);
  assert.equal(redirectOf(longHtml), `/?item=${encodeURIComponent('https://example.test/feed-only')}&utm_source=share&utm_medium=social`);

  const unknown = await share(`/s/${UNKNOWN_SID}`);
  const unknownHtml = await unknown.text();
  assert.equal(unknown.status, 200);
  assert.match(unknownHtml, /no longer in the live feed/);
  assert.equal(redirectOf(unknownHtml), '/?utm_source=share&utm_medium=social');

  for (const bad of ['/s/DEADBEEFDEADBEEF', '/s/deadbeef', '/s/javascript:alert(1)']) {
    const res = await share(bad);
    assert.equal(res.status, 200, bad);
    assert.equal(redirectOf(await res.text()), '/?utm_source=share&utm_medium=social', bad);
  }
}

test('storySid matches the story store on a trailing slash and whitespace', () => {
  assert.equal(storySid('https://example.test/feed-only/'), storySid(' https://example.test/feed-only '));
  assert.match(storySid('https://example.test/a'), /^[0-9a-f]{16}$/);
});

test('every feed card carries the sid of its URL', async (t) => {
  inDir(t, dataTree(t));
  const res = await feedGET(new Request('https://example.test/api/feed'));
  const body = await res.json();
  assert.equal(res.status, 200);
  assert.ok(body.items.length >= 2);
  for (const item of body.items) assert.equal(item.sid, storySid(item.url), item.url);
});

test('/s/<sid> resolves by walking the feed data when no served index exists', async (t) => {
  inDir(t, dataTree(t));
  await assertShareCases();
});

test('/s/<sid> and /s?u= resolve through the deploy-time sid index', async (t) => {
  const tmp = dataTree(t);
  execFileSync(process.execPath, [path.join(ROOT, 'scripts', 'build_served_data.mjs')], { cwd: tmp, stdio: 'pipe' });
  const index = JSON.parse(fs.readFileSync(path.join(tmp, 'data', 'served', 'share_index.json'), 'utf-8'));
  assert.equal(index[storySid(FEED_ONLY.url)].url, FEED_ONLY.url);
  assert.ok(!Object.hasOwn(index, FEED_ONLY.url), 'the index is keyed by sid, not URL');
  // Without the walk, only the index can answer.
  fs.rmSync(path.join(tmp, 'data', 'processed'), { recursive: true });
  inDir(t, tmp);
  await assertShareCases();
});

test('the Worker routes /s/<sid> to the share handler and preloads its data', async () => {
  const worker = (await import('../worker/src/index.js')).default;
  const objects = {
    'data/stories/index.json': {},
    'data/served/share_index.json': { [storySid(FEED_ONLY.url)]: FEED_ONLY },
  };
  const bucket = { get: async (key) => (key in objects ? { json: async () => objects[key] } : null) };
  globalThis.caches = { default: { match: async () => undefined, put: async () => {} } };
  const get = (p) => worker.fetch(new Request(`https://www.llm-digest.com${p}`), { DATA: bucket }, { waitUntil() {} });

  const res = await get(`/s/${storySid(FEED_ONLY.url)}`);
  assert.equal(res.status, 200);
  assert.match(await res.text(), /og:title" content="Feed-only story about agent evals"/);
  assert.equal((await get('/s/not-a-sid')).status, 404);
  assert.equal((await get(`/s/${storySid(FEED_ONLY.url)}/extra`)).status, 404);
});
