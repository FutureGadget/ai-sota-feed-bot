import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import {
  LESSON_REPLAY_DAYS,
  SECTIONS,
  indexHtml,
  lessonHtml,
  lessonOfTheDay,
  localDay,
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

// Today's lesson: the pick rule and the rail markup.

const pool = (...days) => days.map((day, i) => ({ id: `i${i}`, day }));
const dayNumber = (day) => Date.parse(`${day}T00:00:00Z`) / DAY;
const daysFrom = (start, count) => Array.from({ length: count }, (_, n) => new Date(Date.parse(`${start}T00:00:00Z`) + n * DAY).toISOString().slice(0, 10));

test('an item premieres on its day plus its place among the items of that day', () => {
  const items = pool('2026-12-01', '2026-12-01', '2026-12-01', '2026-11-24');
  assert.equal(lessonOfTheDay(items, '2026-12-01').id, 'i0');
  assert.equal(lessonOfTheDay(items, '2026-12-03').id, 'i2', 'the third card of a Dec 1 edition premieres Dec 3');
  assert.equal(lessonOfTheDay(items, '2026-11-24').id, 'i3');
});

test('when two items premiere the same day, the newer batch wins', () => {
  // The eighth card of the Nov 24 edition would premiere Dec 1, the day the Dec 1 edition starts.
  const items = pool('2026-12-01', ...Array(8).fill('2026-11-24'));
  assert.equal(lessonOfTheDay(items, '2026-12-01').id, 'i0');
  assert.equal(lessonOfTheDay(items, '2026-11-30').id, 'i7');
});

test(`a day with no premiere replays only items that premiered more than ${LESSON_REPLAY_DAYS} days before`, () => {
  const items = pool('2026-12-01', '2026-11-20', '2026-11-10', '2026-11-01');
  const archive = items.slice(1);
  assert.equal(lessonOfTheDay(items, '2026-12-07'), archive[dayNumber('2026-12-07') % archive.length]);
  const fortnight = daysFrom('2026-12-02', LESSON_REPLAY_DAYS);
  assert.ok(fortnight.every((day) => lessonOfTheDay(items, day).id !== 'i0'), 'a card does not come back within two weeks of its premiere');
  assert.equal(new Set(fortnight.map((day) => lessonOfTheDay(items, day).id)).size, 3, 'the rotation reaches every older card');
  const later = daysFrom('2026-12-16', 4).map((day) => lessonOfTheDay(items, day).id);
  assert.ok(later.includes('i0'), 'once its two weeks are over, the card joins the replay');
});

test('with nothing older than two weeks, the replay rotates over the whole pool; a future premiere waits for its day', () => {
  const items = pool('2026-12-05', '2026-12-05', '2026-12-04');
  assert.equal(lessonOfTheDay(items, '2026-12-10'), items[dayNumber('2026-12-10') % items.length]);
  const withFuture = pool('2026-12-09', '2026-11-01');
  for (const day of daysFrom('2026-12-01', 8)) assert.equal(lessonOfTheDay(withFuture, day).id, 'i1', day);
  assert.equal(lessonOfTheDay(withFuture, '2026-12-09').id, 'i0');
});

test('the pick is the same for every reader on a day, and null with nothing to pick', () => {
  const items = EN.lesson.techniques;
  assert.equal(lessonOfTheDay(items, '2026-12-20'), lessonOfTheDay([...items], '2026-12-20'));
  assert.equal(lessonOfTheDay([], '2026-12-20'), null);
  assert.equal(lessonOfTheDay(undefined, '2026-12-20'), null);
  assert.equal(lessonOfTheDay(items, 'not a day'), null);
});

test('the local day is the calendar day where the reader is, not the UTC one', () => {
  assert.equal(localDay(new Date(2026, 11, 7, 0, 30)), '2026-12-07');
  assert.equal(localDay(new Date(2026, 0, 5, 23, 59)), '2026-01-05');
});

const technique = (extra = {}) => ({
  id: 'pb-x', href: '/playbook/2026-12-01', day: '2026-12-01', title: 'Pin the `model` id', area: 'Safety', effort: 'low',
  problem: 'Problem text.', apply: `Apply ${'every word '.repeat(80)}to the end.`, result: 'Result text.', ...extra,
});
const concept = (extra = {}) => ({
  id: 'foundations:evals', href: '/foundations/evals', day: '2026-12-04', question: 'What should an eval measure?',
  summary: `Summary ${'that keeps going '.repeat(40)}done.`, ...extra,
});

test('the lesson shows the technique and the concept in full, code spans rendered', () => {
  const html = lessonHtml({ techniques: [technique()], concepts: [concept()] }, '2026-12-01', ctx());
  assert.ok(html.includes(technique().apply), 'a long apply is never cut');
  assert.ok(html.includes(concept().summary), 'a long summary is never cut');
  assert.match(html, /Pin the <code>model<\/code> id/);
  assert.match(html, /<h2 id="fpLessonTry">Try this today<\/h2><span class="fp-ls-src">Playbook · Safety · low effort<\/span>/);
  assert.match(html, /<h2 id="fpLessonConcept">Concept of the day<\/h2>/);
  assert.match(html, /<dt>Problem<\/dt><dd>Problem text\.<\/dd>/);
  assert.match(html, /<a class="fp-ls-more" href="\/playbook" data-lesson-id="pb-x" data-lesson-target="more">More techniques →<\/a>/);
  assert.match(html, /<a class="fp-ls-more" href="\/foundations\/evals" data-lesson-id="foundations:evals" data-lesson-target="more">Read the explanation →<\/a>/);
  assert.doesNotMatch(html, /\bnull\b|\bundefined\b|NaN/);
});

test('lesson links use the localized page when there is one, and an English item is marked', () => {
  const html = lessonHtml({
    techniques: [technique({ localized_href: '/ko/playbook/2026-12-01', lang: 'en' })],
    concepts: [concept({ localized_href: '/ko/foundations/evals' })],
  }, '2026-12-01', ctx({ localHref: (path) => `/ko${path}` }));
  const [tech, con] = html.split('data-lesson="concept"');
  assert.match(tech, /<a href="\/ko\/playbook\/2026-12-01" data-lesson-id="pb-x" data-lesson-target="title" lang="en">/);
  assert.match(tech, /<dd lang="en">Problem text\.<\/dd>/);
  assert.match(tech, />English</);
  assert.match(tech, /href="\/ko\/playbook"/);
  assert.match(con, /href="\/ko\/foundations\/evals"/);
  assert.doesNotMatch(con, /lang="en"|>English</);
});

test('one pool makes one block, and no pools make no lesson', () => {
  const onlyConcepts = lessonHtml({ concepts: [concept()] }, '2026-12-01', ctx());
  assert.deepEqual([...onlyConcepts.matchAll(/data-lesson="(\w+)"/g)].map((m) => m[1]), ['concept']);
  assert.equal(lessonHtml({}, '2026-12-01', ctx()), '');
  assert.equal(lessonHtml(undefined, '2026-12-01', ctx()), '');
});

for (const [name, payload] of Object.entries(PAYLOADS)) {
  test(`${name}: the committed lesson renders for any day`, () => {
    assert.ok(payload.lesson?.techniques?.length && payload.lesson?.concepts?.length);
    const html = lessonHtml(payload.lesson, '2026-12-20', ctx());
    assert.equal([...html.matchAll(/<section class="fp-ls"/g)].length, 2);
    assert.doesNotMatch(html, /\bnull\b|\bundefined\b|NaN|\[object/);
  });
}
