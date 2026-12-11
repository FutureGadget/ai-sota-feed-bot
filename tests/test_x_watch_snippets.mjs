// Runs the x-watch SKILL.md snippets in headless Chrome against X-shaped pages.
//
// The snippets are read out of SKILL.md, so the prompt the routine follows and
// this test cannot drift. Chrome is driven over the DevTools pipe, with no
// npm dependency; set CHROME_PATH to pick a binary. Without Chrome it skips.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const SKILL = fs.readFileSync(path.join(ROOT, '.agents/skills/x-watch/SKILL.md'), 'utf-8');

const blocks = [...SKILL.matchAll(/```js\n([\s\S]*?)```/g)].map((m) => m[1].replace(/^ {3}/gm, ''));
const timelineSnippet = blocks.find((b) => b.includes("('HANDLE', 'SINCE')"));
const threadSnippet = blocks.find((b) => b.includes('thread.push'));
assert.ok(timelineSnippet, 'SKILL.md has the timeline snippet');
assert.ok(threadSnippet, 'SKILL.md has the thread snippet');

function findChrome() {
  const candidates = [
    process.env.CHROME_PATH,
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome',
    '/usr/bin/google-chrome-stable',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
  ];
  return candidates.find((p) => p && fs.existsSync(p));
}

class Cdp {
  constructor(child) {
    this.next = 1;
    this.pending = new Map();
    this.listeners = [];
    this.buffer = '';
    this.input = child.stdio[3];
    child.stdio[4].on('data', (chunk) => {
      this.buffer += chunk.toString('utf-8');
      let end;
      while ((end = this.buffer.indexOf('\0')) >= 0) {
        const msg = JSON.parse(this.buffer.slice(0, end));
        this.buffer = this.buffer.slice(end + 1);
        if (msg.id && this.pending.has(msg.id)) {
          const { resolve, reject } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) reject(new Error(`${msg.error.message}`));
          else resolve(msg.result);
        } else if (msg.method) {
          this.listeners.forEach((fn) => fn(msg));
        }
      }
    });
  }

  send(method, params = {}, sessionId) {
    const id = this.next++;
    this.input.write(`${JSON.stringify({ id, method, params, sessionId })}\0`);
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }

  once(method, sessionId) {
    return new Promise((resolve) => {
      const fn = (msg) => {
        if (msg.method !== method || msg.sessionId !== sessionId) return;
        this.listeners = this.listeners.filter((l) => l !== fn);
        resolve(msg.params);
      };
      this.listeners.push(fn);
    });
  }
}

const time = (handle, id, iso) => `<a href="/${handle}/status/${id}" role="link"><time datetime="${iso}">1h</time></a>`;
const names = (name, handle) =>
  `<div data-testid="User-Name"><a href="/${handle}" role="link"><span>${name}</span></a><a href="/${handle}" role="link"><span>@${handle}</span></a></div>`;
const cell = (inner) => `<div data-testid="cellInnerDiv"><div>${inner}</div></div>`;
const post = (id, text, extra = '', minute = 59 - id) => cell(`
  <article data-testid="tweet" role="article">
    ${names('Tester', 'tester')}
    ${time('tester', id, `2026-12-04T10:${String(minute).padStart(2, '0')}:00.000Z`)}
    <div data-testid="tweetText"><span>${text}</span></div>
    ${extra}
  </article>`);
const quote = (inner) => `
  <div tabindex="0" role="link">
    ${names('Quoted Person', 'quoted')}
    <time datetime="2026-12-04T08:00:00.000Z">2h</time>
    <div data-testid="tweetText"><span>Quoted words.</span></div>
    ${inner}
  </div>`;
const cover = '<div data-testid="article-cover-image"><img alt="" src="data:,"></div>';
const articleQuote = (id, tweet) => `
  <div tabindex="0" role="link" id="quote-${id}">
    ${names('Quoted Person', 'quoted')}
    <time datetime="2026-11-03T08:00:00.000Z">Nov 3</time>
    <div>${cover}</div>
    <div><span>Article title</span></div><div><span>Article preview.</span></div>
  </div>${tweet ? `<script>document.getElementById('quote-${id}')['__reactFiber$test'] =
    {memoizedProps: {quotingTweet: {}, tweet: ${JSON.stringify(tweet)}}, return: null};</script>` : ''}`;
const ownArticle = (id) => cell(`
  <article data-testid="tweet" role="article">
    ${names('Tester', 'tester')}
    ${time('tester', id, '2026-12-04T09:00:00.000Z')}
    <div role="link">${cover}<div><span>My article title</span></div></div>
  </article>`);
const media = (testid, label, inner) =>
  `<div data-testid="${testid}"><a href="https://t.co/abc" role="link" target="_blank"${label ? ` aria-label="${label}"` : ''}>
     <div aria-label="Image"><img alt="" src="data:,"></div>${inner}</a></div>`;
// X's rendering: a mention sits in an inline-flex box, an emoji can be an image, and a
// link hides its scheme and the cut-off tail in absolutely positioned spans, so
// innerText splits all three onto lines of their own.
const hidden = (text) => `<span aria-hidden="true" style="position:absolute;opacity:0">${text}</span>`;
const mention = (handle) =>
  `<div style="display:inline-flex"><span style="display:block"><a href="/${handle}" role="link">@${handle}</a></span></div>`;
const xLink = (shown, tail = '') =>
  `<a href="https://t.co/q" role="link">${hidden('https://')}${shown}${tail ? `${hidden(tail)}<span>…</span>` : ''}</a>`;
const photo = '<div data-testid="tweetPhoto"><img alt="" src="data:,"></div>';
const wrapper = (inner) => `<div data-testid="card.wrapper"><div>${inner}</div></div>`;

const shapes = {
  1: ['small card with a detail column', wrapper(`${media('card.layoutSmall.media', '', '')}
      <div data-testid="card.layoutSmall.detail"><a href="https://t.co/abc" role="link">
        <div><span>small.example</span></div><div><span><span>Small card title</span></span></div><div><span>A description.</span></div></a></div>`)],
  2: ['large card with a domain overlay and a labelled link', wrapper(media('card.layoutLarge.media',
      'large.example Large card title', '<div><span>large.example</span></div>'))],
  3: ['large card that shows no text', wrapper(media('card.layoutLarge.media', 'silent.example Silent card title', ''))],
  4: ['card without card.wrapper, title in a nested span', `<div><div data-testid="card.layoutLarge.media">
      <a href="https://t.co/abc" role="link"><div><span><span>Nested card title</span></span></div>
      <div><span>From nowrap.example</span></div></a></div></div>`],
  5: ['video player card with a duration overlay', wrapper(media('card.layoutLarge.media',
      'youtube.com Talk recording', '<div><span>12:34</span></div>'))],
  6: ['large card with a headline overlay and the domain below the card', `${wrapper(media('card.layoutLarge.media', '',
      '<div><span>Overlay headline</span></div>'))}<div><a href="https://t.co/abc" role="link"><span>From below.example</span></a></div>`],
  7: ['large card that shows only its domain', wrapper(media('card.layoutLarge.media', '', '<div><span>bare.example</span></div>'))],
};

const expectedLinks = {
  1: { title: 'Small card title', domain: 'small.example' },
  2: { title: 'Large card title', domain: 'large.example' },
  3: { title: 'Silent card title', domain: 'silent.example' },
  4: { title: 'Nested card title', domain: 'nowrap.example' },
  5: { title: 'Talk recording', domain: 'youtube.com' },
  6: { title: 'Overlay headline', domain: 'below.example' },
  7: { title: '', domain: 'bare.example' },
};

const profile = [
  ...Object.entries(shapes).map(([id, [label, card]]) => post(Number(id), `Post ${id}: ${label}`, card)),
  post(10, 'Look at this.', quote(wrapper(media('card.layoutLarge.media', 'inside.example Card of the quote', '')))),
  post(11, 'A thread starts here.', '<a href="/tester/status/11" role="link"><span>Show this thread</span></a>'),
  post(12, 'Another thread starts here.'),
  cell('<a href="/tester/status/12" role="link"><span>Show this thread</span></a>'),
  post(13, 'Read <a href="https://t.co/xyz">example.org/post</a> today.'),
  post(14, 'Unknown card shape.', '<div data-testid="card.someNewLayout"><div><img alt="" src="data:,"></div></div>'),
  post(15, 'Plain words, nothing else.'),
  post(16, 'Native video.', '<div data-testid="videoComponent"><div data-testid="videoPlayer"><video></video></div></div>'),
  post(17, 'A reply in a thread.'),
  cell('<a href="/tester/status/99" role="link"><span>Show this thread</span></a>'),
  post(18, 'My take on my article.', articleQuote(18,
    { id_str: '555', user: { screen_name: 'quoted' }, article: { title: 'Article title', preview_text: 'Article preview.' } })),
  post(19, 'Quoting an article the page has no data for.', articleQuote(19, null)),
  ownArticle(20),
  post(21, `Hi ${mention('sh_reya')} look <img alt="👀" src="data:,"> ${xLink('luma.com/ai-sq', 'l/long')}`, photo),
  post(22, 'Quoting a bare link.', `<div tabindex="0" role="link">${names('Quoted Person', 'quoted')}
    <time datetime="2026-12-04T08:00:00.000Z">2h</time>
    <div data-testid="tweetText"><span>Join now\n\n</span><span>${hidden('https://')}radius.example</span></div></div>`),
].join('\n');

const reply = cell(`<article data-testid="tweet" role="article">${names('Someone', 'someoneelse')}
  ${time('someoneelse', 103, '2026-12-04T11:03:00.000Z')}<div data-testid="tweetText">A reply.</div></article>`);
const statusPage = (id) => (id === '12'
  ? [post(12, 'First.', '', 0), reply]
  : [post(Number(id), 'First.', '', 0), post(101, `Second, ${mention('quoted')}.`, '', 1), post(102, 'Third.', '', 2), reply]
).join('\n');

function page(url) {
  const { pathname } = new URL(url);
  const status = pathname.match(/^\/tester\/status\/(\d+)$/);
  return `<!doctype html><html><body><main>${status ? statusPage(status[1]) : profile}</main></body></html>`;
}

const chrome = findChrome();
if (!chrome) {
  console.log('test_x_watch_snippets: skipped, no Chrome found (set CHROME_PATH)');
  process.exit(0);
}

const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), 'xw-chrome-'));
const args = ['--headless=new', '--remote-debugging-pipe', `--user-data-dir=${profileDir}`, '--no-first-run',
  '--no-default-browser-check', '--disable-gpu', 'about:blank'];
if (process.platform === 'linux') args.push('--no-sandbox');
const child = spawn(chrome, args, { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
const fail = (why) => {
  child.kill('SIGKILL');
  console.error(`test_x_watch_snippets: ${why} (${chrome})`);
  process.exit(1);
};
const watchdog = setTimeout(() => fail('timed out'), 60000);
let done = false;
child.once('error', (err) => fail(`Chrome did not start: ${err.message}`));
child.once('exit', (code) => done || fail(`Chrome exited early with ${code}`));

try {
  const cdp = new Cdp(child);
  const { targetId } = await cdp.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await cdp.send('Target.attachToTarget', { targetId, flatten: true });
  cdp.listeners.push((msg) => {
    if (msg.method !== 'Fetch.requestPaused' || msg.sessionId !== sessionId) return;
    const body = Buffer.from(page(msg.params.request.url)).toString('base64');
    cdp.send('Fetch.fulfillRequest', { requestId: msg.params.requestId, responseCode: 200,
      responseHeaders: [{ name: 'Content-Type', value: 'text/html; charset=utf-8' }], body }, sessionId);
  });
  await cdp.send('Fetch.enable', { patterns: [{ urlPattern: 'https://x.com/*' }] }, sessionId);
  await cdp.send('Page.enable', {}, sessionId);

  const navigate = async (url) => {
    const loaded = cdp.once('Page.loadEventFired', sessionId);
    await cdp.send('Page.navigate', { url }, sessionId);
    await loaded;
  };
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await cdp.send('Runtime.evaluate', { expression, returnByValue: true }, sessionId);
    assert.equal(exceptionDetails, undefined, JSON.stringify(exceptionDetails));
    return result.value;
  };

  await navigate('https://x.com/tester');
  const timeline = timelineSnippet.replace("('HANDLE', 'SINCE')", "('tester', '2026-12-04T00:00:00Z')");
  const summary = JSON.parse(await evaluate(timeline));
  const again = JSON.parse(await evaluate(timeline));
  const xw = await evaluate('window.__xw');
  const byId = Object.fromEntries(xw.kept.map((p) => [p.url.split('/').pop(), p]));
  const status = (id) => `https://x.com/tester/status/${id}`;

  assert.equal(summary.stop, false);
  assert.deepEqual(again.kept, summary.kept, 'a rerun on the same page keeps nothing twice');
  for (const [id, link] of Object.entries(expectedLinks)) {
    assert.deepEqual(byId[id].link, link, `link card shape ${id}: ${shapes[id][0]}`);
  }
  for (const id of ['10', '11', '12', '13', '14', '15', '16', '17', '18', '19', '20']) {
    assert.equal(byId[id].link, undefined, `post ${id} has no link of its own`);
  }
  assert.equal(byId['10'].kind, 'quote');
  assert.equal(byId['10'].quoted.author, 'Quoted Person');
  assert.deepEqual([byId['18'].kind, byId['18'].text, byId['18'].quoted], ['quote', 'My take on my article.',
    { text: 'Article title\nArticle preview.', url: 'https://x.com/quoted/status/555', handle: 'quoted', author: 'Quoted Person' }],
    'a quote of an X Article keeps its own text and quotes the article title and preview');
  assert.deepEqual([byId['19'].kind, byId['19'].quoted], ['post', undefined],
    'a quote of an X Article without page data is kept as a plain post');
  assert.deepEqual([byId['20'].kind, byId['20'].text], ['article', ''], 'an X Article of the account is still an article');

  assert.equal(byId['21'].text, 'Hi @sh_reya look 👀 https://luma.com/ai-sql/long',
    'post text keeps mentions inline, reads emoji images and saves full URLs');
  assert.equal(byId['22'].quoted.text, 'Join now\n\nhttps://radius.example',
    'a quote card URL is read whole, without a line break after the scheme');

  assert.deepEqual(summary.threads, [status(11), status(12)], 'threads: a link in the post and a link in the next cell');

  const diag = Object.fromEntries(xw.diag.map((d) => [`${d.type}:${d.url.split('/').pop()}`, d]));
  assert.deepEqual(Object.keys(diag).sort(), ['link:10', 'link:13', 'link:14', 'link:7', 'thread:17'],
    'diagnostics cover only the posts whose link or thread signal went unread; a URL beside a photo is not one');
  assert.equal(summary.diag, 5);
  assert.deepEqual(diag['link:7'].why, ['card', 'no-title']);
  assert.deepEqual(diag['link:7'].cards, [{ path: 'div[card.wrapper]', inQuote: false, lines: 1, labels: 1 }]);
  assert.deepEqual(diag['link:10'].why, ['quote-card']);
  assert.equal(diag['link:10'].cards[0].inQuote, true);
  assert.match(diag['link:10'].cards[0].path, /^div@link>div\[card\.wrapper\]$/);
  assert.deepEqual(diag['link:13'].why, ['text-url']);
  assert.deepEqual(diag['link:13'].cards, []);
  assert.ok(diag['link:13'].testids.includes('tweetText'));
  assert.deepEqual(diag['link:14'].why, ['card']);
  assert.equal(diag['link:14'].cards[0].path, 'div[card.someNewLayout]');
  assert.equal(diag['link:14'].cards[0].inQuote, false);
  assert.deepEqual(diag['thread:17'].links, [{ path: 'next-cell>div>a@link' }]);
  const serialized = JSON.stringify(xw.diag);
  for (const text of ['Read', 'Unknown card shape', 'A reply in a thread', 'Show this thread']) {
    assert.ok(!serialized.includes(text), `diagnostics carry no page text (${text})`);
  }

  await navigate(status(11));
  const thread = JSON.parse(await evaluate(threadSnippet));
  assert.deepEqual(thread.thread, ['Second, @quoted.', 'Third.'], 'the thread stops at the first post by someone else');
  assert.equal(thread.seen, undefined);

  await navigate(status(12));
  const empty = JSON.parse(await evaluate(threadSnippet));
  assert.deepEqual(empty, { id: '12', thread: [], seen: { articles: 2, at: 0, next: ['someoneelse'] } },
    'an empty thread reports what the page showed');

  console.log('test_x_watch_snippets: ok');
} finally {
  done = true;
  clearTimeout(watchdog);
  const exited = new Promise((resolve) => child.once('exit', resolve));
  child.kill();
  await exited;
  try {
    fs.rmSync(profileDir, { recursive: true, force: true, maxRetries: 5 });
  } catch (err) {
    console.warn(`test_x_watch_snippets: left ${profileDir} behind (${err.code})`);
  }
}
