import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import {
  SECTIONS,
  indexHtml,
  parsePayload,
  sectionHtml,
  sectionNews,
  sectionState,
  sitePath,
  toggled,
  zoneModel,
} from '../web/home-sections.js';

// The rules and markup of the "Beyond today" zone (web/home-sections.js),
// against the payload files the home pages fetch.

const DAY = 86400000;
const payloadFile = (name) => JSON.parse(fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8'));
const PAYLOADS = Object.fromEntries(
  fs.readdirSync(new URL('../web/', import.meta.url))
    .filter((name) => /^home-sections(-[a-z-]+)?\.json$/.test(name))
    .map((name) => [name, payloadFile(name)]),
);
const EN = PAYLOADS['home-sections.json'];
const NOW = Date.parse('2026-12-06T12:00:00Z');
const ctx = (extra = {}) => ({
  statuses: {},
  lastVisit: 0,
  relTime: () => '2h ago',
  localHref: (path) => path,
  ...extra,
});

const weekly = (extra = {}) => ({
  id: 'weekly', period_days: 7, stale_collapses: true, updated_at: '2026-12-04T00:00:00Z', tracked: ['weekly:2026-W49'], ...extra,
});

test('a hand-closed section is closed, whatever else holds', () => {
  const section = weekly({ updated_at: '2026-10-01T00:00:00Z' });
  assert.equal(sectionState({ section, statuses: { 'weekly:2026-W49': 'seen' }, now: NOW, closedByHand: true }), 'closed');
});

test('stale wins over read, and read over open', () => {
  const old = weekly({ updated_at: '2026-10-01T00:00:00Z' });
  assert.equal(sectionState({ section: old, statuses: { 'weekly:2026-W49': 'seen' }, now: NOW, closedByHand: false }), 'stale');
  const fresh = weekly();
  assert.equal(sectionState({ section: fresh, statuses: { 'weekly:2026-W49': 'seen' }, now: NOW, closedByHand: false }), 'read');
  assert.equal(sectionState({ section: fresh, statuses: { 'weekly:2026-W49': 'new' }, now: NOW, closedByHand: false }), 'open');
});

test('a section turns stale only after more than two of its periods', () => {
  const updated = Date.parse('2026-12-01T00:00:00Z');
  const section = weekly({ updated_at: '2026-12-01T00:00:00Z' });
  const state = (now) => sectionState({ section, statuses: {}, now, closedByHand: false });
  assert.equal(state(updated + 14 * DAY), 'open', 'exactly two periods is not stale yet');
  assert.equal(state(updated + 14 * DAY + 1), 'stale');
  assert.equal(sectionState({ section: { ...section, stale_collapses: false }, statuses: {}, now: updated + 400 * DAY, closedByHand: false }), 'open', 'a reference section never goes stale');
});

test('a section is read only when every item it shows was opened', () => {
  const section = { id: 'map', period_days: 1, stale_collapses: false, updated_at: '2026-12-04', tracked: ['map:a', 'map:b'] };
  const state = (statuses) => sectionState({ section, statuses, now: NOW, closedByHand: false });
  assert.equal(state({ 'map:a': 'seen', 'map:b': 'seen' }), 'read');
  assert.equal(state({ 'map:a': 'seen', 'map:b': 'unread' }), 'open');
  assert.equal(state({ 'map:a': 'seen', 'map:b': null }), 'open', 'an unknown status (catalog not loaded) keeps the section open');
  assert.equal(state({}), 'open');
});

test('a section that tracks nothing (the radar) is never read', () => {
  const radar = EN.sections.find((s) => s.id === 'radar');
  assert.deepEqual(radar.tracked, []);
  assert.equal(sectionState({ section: radar, statuses: {}, now: Date.parse(radar.updated_at), closedByHand: false }), 'open');
});

test('news counts new and updated items, not unread or seen ones', () => {
  const section = { tracked: ['a', 'b', 'c', 'd'] };
  assert.equal(sectionNews({ section, statuses: { a: 'new', b: 'updated', c: 'unread', d: 'seen' }, lastVisit: NOW }), 2);
});

test('radar news counts the rows dated after the last visit, and none on a first visit', () => {
  const section = {
    tracked: [],
    models: { rows: [{ release_date: '2026-12-05' }, { release_date: '2026-12-01' }] },
    skills: { rows: [{ first_seen: '2026-12-04' }, { first_seen: null }] },
  };
  assert.equal(sectionNews({ section, statuses: {}, lastVisit: Date.parse('2026-12-03T08:00:00Z') }), 2);
  assert.equal(sectionNews({ section, statuses: {}, lastVisit: 0 }), 0);
});

for (const [name, payload] of Object.entries(PAYLOADS)) {
  test(`${name}: every section renders open and as a line, with nothing absent printed`, () => {
    assert.ok(parsePayload(payload), 'the committed payload has the shape the module reads');
    const model = zoneModel({ payload, statuses: {}, now: NOW, lastVisit: NOW - 3 * DAY, closed: {}, peeked: new Set() });
    assert.deepEqual(model.map((m) => m.section.id), payload.sections.map((s) => s.id), 'no section of the payload is dropped');
    for (const entry of model) {
      for (const shown of [true, false]) {
        const html = sectionHtml({ ...entry, shown }, ctx());
        assert.match(html, new RegExp(`id="home-section-${entry.section.id}"`));
        assert.doesNotMatch(html, /\bnull\b|\bundefined\b|NaN|\[object/, `${entry.section.id} prints an absent value`);
        assert.doesNotMatch(html, /<span class="hs-(tag|new)">\s*<\/span>/, 'no empty tag');
      }
    }
  });
}

test('every id the payload builder knows has a renderer, and an unknown id is skipped', () => {
  const config = fs.readFileSync(new URL('../config/home_sections.yaml', import.meta.url), 'utf8');
  const ids = [...config.matchAll(/^\s+- id: (\w+)/gm)].map((m) => m[1]);
  assert.deepEqual(ids.filter((id) => !Object.hasOwn(SECTIONS, id)), []);
  const payload = { version: 1, sections: [{ id: 'mystery', tracked: [] }, ...EN.sections] };
  const model = zoneModel({ payload, statuses: {}, now: NOW, lastVisit: 0, closed: {}, peeked: new Set() });
  assert.ok(!model.some((m) => m.section.id === 'mystery'));
  assert.equal(parsePayload({ version: 2, sections: [] }), null);
});

test('a hostile title and a foreign link never reach the markup', () => {
  const section = {
    id: 'map', href: '/map', period_days: 1, stale_collapses: false, updated_at: '2026-12-04', tracked: ['map:x'],
    items: [{ id: 'map:x', href: 'javascript:alert(1)', title: '<img src=x onerror=alert(1)>', added: '"><script>x</script>', date: '2026-12-04', entry_count: 2 }],
  };
  const html = sectionHtml({ section, state: 'open', news: 0, shown: true }, ctx());
  assert.doesNotMatch(html, /<img|<script|javascript:/);
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  const playbook = EN.sections.find((s) => s.id === 'playbook');
  const card = { ...playbook.edition.cards[0], title: '<b>bold</b> `<i>x</i>`', apply: 'run `rm <dir>`' };
  const cards = sectionHtml({ section: { ...playbook, edition: { ...playbook.edition, cards: [card] } }, state: 'open', news: 0, shown: true }, ctx());
  assert.doesNotMatch(cards, /<b>|<i>|<dir>/);
  assert.match(cards, /<code>&lt;i&gt;x&lt;\/i&gt;<\/code>/, 'code spans keep their text escaped');
  assert.equal(sitePath('//evil.example/x'), '');
  assert.equal(sitePath('/\\evil.example'), '');
  assert.equal(sitePath('/storyline/a'), '/storyline/a');
});

test('an item still in English carries lang="en" and the English mark; a translated one neither', () => {
  const base = EN.sections.find((s) => s.id === 'foundations');
  const [first, second] = base.items;
  const section = { ...base, items: [{ ...first, lang: 'en' }, second] };
  const html = sectionHtml({ section, state: 'open', news: 0, shown: true }, ctx());
  const rows = html.split('class="hs-fd-row"').slice(1);
  assert.match(rows[0], /lang="en"/);
  assert.match(rows[0], />English</);
  assert.doesNotMatch(rows[1], /lang="en"|>English</);
});

test('the models table always names the sources of its numbers, as links', () => {
  const radar = EN.sections.find((s) => s.id === 'radar');
  assert.ok(radar.models.attribution.length);
  const html = sectionHtml({ section: radar, state: 'open', news: 0, shown: true }, ctx());
  for (const { name, url } of radar.models.attribution) {
    assert.match(html, new RegExp(`<a href="${url.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&')}"[^>]*>${name}</a>`));
  }
  const noPrice = { ...radar, models: { ...radar.models, rows: [{ ...radar.models.rows[0], price_blended_per_1m: null }] } };
  assert.match(sectionHtml({ section: noPrice, state: 'open', news: 0, shown: true }, ctx()), /<td class="hs-num hs-right">-<\/td>/, 'a missing price is a dash');
});

test('a thread with no score shows no score', () => {
  const community = EN.sections.find((s) => s.id === 'community');
  const section = { ...community, thread: { ...community.thread, score: null, top_comment: { ...community.thread.top_comment, score: null } } };
  assert.doesNotMatch(sectionHtml({ section, state: 'open', news: 0, shown: true }, ctx()), /▲/);
});

test('the index lists only open sections with news, and is absent without them', () => {
  const entries = [
    { section: EN.sections[0], state: 'open', news: 2, shown: true },
    { section: EN.sections[2], state: 'closed', news: 1, shown: false },
    { section: EN.sections[3], state: 'open', news: 0, shown: true },
  ];
  const html = indexHtml(entries, 0);
  assert.deepEqual([...html.matchAll(/data-home-index-link="(\w+)"/g)].map((m) => m[1]), ['storylines']);
  assert.match(html, /href="#home-section-storylines"/);
  assert.match(html, /2 moved/);
  assert.equal(indexHtml(entries.slice(1), 0), '');
});

test('a collapsed line says why and marks news', () => {
  const html = sectionHtml({ section: weekly({ href: '/weekly', edition: {} }), state: 'stale', news: 1, shown: false }, ctx());
  assert.match(html, /no update since Dec 4/);
  assert.match(html, /class="hs-new"/);
  assert.match(html, /aria-expanded="false" aria-controls="home-section-weekly-body"/);
});

test('collapse and open change the reader state only by hand', () => {
  const none = { closed: {}, peeked: new Set() };
  const collapse = toggled({ id: 'map', state: 'open', shown: true, ...none });
  assert.deepEqual(collapse.closed, { map: true });
  assert.equal(collapse.event, true);
  const reopen = toggled({ id: 'map', state: 'closed', shown: false, closed: { map: true }, peeked: new Set() });
  assert.deepEqual(reopen.closed, {});
  assert.equal(reopen.event, false);
  const peek = toggled({ id: 'weekly', state: 'read', shown: false, ...none });
  assert.deepEqual(peek.closed, {}, 'opening a read section is for this page view only');
  assert.ok(peek.peeked.has('weekly'));
  assert.equal(peek.event, null);
  const unpeek = toggled({ id: 'weekly', state: 'read', shown: true, closed: {}, peeked: peek.peeked });
  assert.deepEqual(unpeek.closed, {});
  assert.ok(!unpeek.peeked.has('weekly'));
  assert.equal(unpeek.event, null);
});

test('no rule draws the zone while the page has hidden it', () => {
  // The page hides the zone on every view but the Brief with the hidden
  // attribute. A rule that sets display on the zone itself outranks that
  // attribute unless it leaves a hidden zone out.
  const css = fs.readFileSync(new URL('../web/home-sections.css', import.meta.url), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '');
  const onZone = (selector) => /^\.home-sections(?![\w-])[^\s>+~]*$/.test(selector);
  const drawing = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter(([, , body]) => /(^|;)\s*display\s*:\s*(?!none)/.test(body))
    .flatMap(([, selectors]) => selectors.split(',').map((selector) => selector.trim()))
    .filter(onZone);
  assert.ok(drawing.length > 0, 'the drawn zone has a display rule');
  for (const selector of drawing) {
    assert.match(selector, /:not\(\[hidden\]\)/, `${selector} also draws a hidden zone`);
  }
});
