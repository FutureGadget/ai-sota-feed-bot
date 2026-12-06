import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../web/index.html', import.meta.url), 'utf8');

function extractFunction(name) {
  const start = source.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `missing ${name}`);
  const brace = source.indexOf('{', start);
  let depth = 0;
  for (let i = brace; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') depth -= 1;
    if (depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}

const context = vm.createContext({ Date });
vm.runInContext(
  `${extractFunction('localDateBoundaryUtc')}\n${extractFunction('toDateInput')}`,
  context,
);

test('local calendar boundaries are sent as explicit UTC instants', () => {
  const start = context.localDateBoundaryUtc('2026-06-21');
  const end = context.localDateBoundaryUtc('2026-06-21', true);
  assert.match(start, /Z$/);
  assert.match(end, /Z$/);
  assert.equal(new Date(end).getTime() - new Date(start).getTime() + 1, 24 * 60 * 60 * 1000);
});

test('calendar boundaries respect the reader timezone and DST', () => {
  const fn = extractFunction('localDateBoundaryUtc');
  const script = `${fn}
    console.log(JSON.stringify({
      start: localDateBoundaryUtc('2026-03-08'),
      end: localDateBoundaryUtc('2026-03-08', true),
    }));`;
  const output = execFileSync(process.execPath, ['-e', script], {
    encoding: 'utf8',
    env: { ...process.env, TZ: 'America/Los_Angeles' },
  });
  const range = JSON.parse(output);
  assert.equal(range.start, '2026-03-08T08:00:00.000Z');
  assert.equal(range.end, '2026-03-09T06:59:59.999Z');
  assert.equal(new Date(range.end).getTime() - new Date(range.start).getTime() + 1, 23 * 60 * 60 * 1000);
});

test('Past 24h sends a rolling arrival window, not the local calendar day', () => {
  const script = `
    const NativeDate = Date;
    class FixedDate extends NativeDate {
      constructor(...args) {
        super(...(args.length ? args : ['2026-06-21T03:30:00.000Z']));
      }
      static now() { return new NativeDate('2026-06-21T03:30:00.000Z').getTime(); }
    }
    globalThis.Date = FixedDate;
    ${extractFunction('localDateBoundaryUtc')}
    ${extractFunction('toDateInput')}
    ${extractFunction('localeParam')}
    ${extractFunction('buildFeedUrl')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = '1';
    const limitState = '200';
    const window = { location: { origin: 'https://example.test' }, UI: { locale: 'en', defaultLocale: 'en' } };
    function getSelectedLabels() { return ['brief']; }
    console.log(buildFeedUrl());
  `;
  const output = execFileSync(process.execPath, ['-e', script], {
    encoding: 'utf8',
    env: { ...process.env, TZ: 'America/Los_Angeles' },
  }).trim();
  const url = new URL(output, 'https://example.test');
  assert.equal(url.searchParams.get('from'), '2026-06-20T03:30:00.000Z');
  assert.equal(url.searchParams.get('to'), '2026-06-21T03:30:00.000Z');
  assert.equal(url.searchParams.get('window'), 'arrival');
  assert.equal(url.searchParams.get('days'), null);
});

test('wider presets keep local calendar boundaries and publish-date windows', () => {
  const script = `
    const NativeDate = Date;
    class FixedDate extends NativeDate {
      constructor(...args) {
        super(...(args.length ? args : ['2026-06-21T03:30:00.000Z']));
      }
      static now() { return new NativeDate('2026-06-21T03:30:00.000Z').getTime(); }
    }
    globalThis.Date = FixedDate;
    ${extractFunction('localDateBoundaryUtc')}
    ${extractFunction('toDateInput')}
    ${extractFunction('localeParam')}
    ${extractFunction('buildFeedUrl')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = '3';
    const limitState = '200';
    const window = { location: { origin: 'https://example.test' }, UI: { locale: 'en', defaultLocale: 'en' } };
    function getSelectedLabels() { return ['brief']; }
    console.log(buildFeedUrl());
  `;
  const output = execFileSync(process.execPath, ['-e', script], {
    encoding: 'utf8',
    env: { ...process.env, TZ: 'America/Los_Angeles' },
  }).trim();
  const url = new URL(output, 'https://example.test');
  assert.equal(url.searchParams.get('from'), '2026-06-18T07:00:00.000Z');
  assert.equal(url.searchParams.get('to'), '2026-06-21T06:59:59.999Z');
  assert.equal(url.searchParams.get('window'), null);
});

test('readers who open the Brief within the same five minutes ask for the same window', () => {
  // The edge caches a reply by its URL for five minutes. A window that ends
  // at the reader's own millisecond is a URL nobody else asks for.
  const script = `
    ${extractFunction('localDateBoundaryUtc')}
    ${extractFunction('toDateInput')}
    ${extractFunction('localeParam')}
    ${extractFunction('buildFeedUrl')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = '1';
    const limitState = '200';
    globalThis.window = { location: { origin: 'https://example.test' }, UI: { locale: 'en', defaultLocale: 'en' } };
    function getSelectedLabels() { return ['brief']; }
    const at = (iso) => { Date.now = () => Date.parse(iso); return buildFeedUrl(); };
    console.log(JSON.stringify([at('2026-12-06T10:01:07.123Z'), at('2026-12-06T10:04:59.999Z'), at('2026-12-06T10:05:00.001Z')]));
  `;
  const [first, sameWindow, nextWindow] = JSON.parse(execFileSync(process.execPath, ['-e', script], { encoding: 'utf8' }));
  assert.equal(first, sameWindow);
  assert.notEqual(first, nextWindow);
  const url = new URL(first, 'https://example.test');
  assert.equal(url.searchParams.get('window'), 'arrival');
  assert.equal(url.searchParams.get('to'), '2026-12-06T10:05:00.000Z', 'the window ends at the next five-minute mark, so nothing current is left out');
  assert.equal(url.searchParams.get('from'), '2026-12-05T10:05:00.000Z', 'and it is 24 hours long');
});

test('a page in another language asks the feed API for that language', () => {
  const script = `
    ${extractFunction('localDateBoundaryUtc')}
    ${extractFunction('toDateInput')}
    ${extractFunction('localeParam')}
    ${extractFunction('buildFeedUrl')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = 'all';
    const limitState = '200';
    const ui = (locale) => ({ locale, defaultLocale: 'en' });
    const urlFor = (locale) => {
      globalThis.window = { location: { origin: 'https://example.test' }, UI: ui(locale) };
      return buildFeedUrl();
    };
    function getSelectedLabels() { return ['brief']; }
    console.log(JSON.stringify({ en: urlFor('en'), ko: urlFor('ko') }));
  `;
  const urls = JSON.parse(execFileSync(process.execPath, ['-e', script], { encoding: 'utf8' }));
  assert.equal(new URL(urls.en, 'https://example.test').searchParams.get('locale'), null);
  assert.equal(new URL(urls.ko, 'https://example.test').searchParams.get('locale'), 'ko');
  assert.equal(new URL(urls.ko, 'https://example.test').searchParams.get('label'), 'brief');
});
