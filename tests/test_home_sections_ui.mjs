import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import {
  lessonHtml,
  lessonOfTheDay,
  localDay,
  mount,
  parsePayload,
} from '../web/home-sections.js';

// The rail lesson's rules and markup and the row's visibility and events
// (web/home-sections.js), against the payload files the home pages fetch.

const DAY = 86400000;
const payloadFile = (name) => JSON.parse(fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8'));
const PAYLOADS = Object.fromEntries(
  fs.readdirSync(new URL('../web/', import.meta.url))
    .filter((name) => /^home-sections(-[a-z-]+)?\.json$/.test(name))
    .map((name) => [name, payloadFile(name)]),
);
const EN = PAYLOADS['home-sections.json'];
const ctx = (extra = {}) => ({ localHref: (path) => path, ...extra });

test('only a payload of this version is read', () => {
  for (const payload of Object.values(PAYLOADS)) assert.equal(parsePayload(payload), payload);
  for (const other of [null, {}, { version: 1, sections: [] }, { version: 2 }]) assert.equal(parsePayload(other), null);
});

test('the row shows on the default view only, with or without a payload, and a click names its problem', async () => {
  const listeners = {};
  const zone = { hidden: false, querySelectorAll: () => [], addEventListener: (type, fn) => { listeners[type] = fn; } };
  const sent = [];
  let onDefault = false;
  globalThis.window = {};
  globalThis.document = { getElementById: () => zone, querySelector: () => null, addEventListener() {} };
  try {
    mount({ payload: Promise.resolve(null), localHref: (path) => path, capture: (event, props) => sent.push([event, props]), onDefaultView: () => onDefault });
    assert.equal(zone.hidden, true);
    onDefault = true;
    window.aiFeedHomeSections.sync();
    assert.equal(zone.hidden, false);
    listeners.click({ target: { closest: () => ({ dataset: { problem: 'cost', problemPos: '5' } }) } });
    listeners.click({ target: { closest: () => null } });
    assert.deepEqual(sent, [['home_section_click', { section: 'problems', id: 'cost', position: 5 }]]);
    await Promise.resolve();
  } finally {
    delete globalThis.window;
    delete globalThis.document;
  }
});

// Today's lesson: the day lookup and the rail markup.

const isoDay = (start, n) => new Date(Date.parse(`${start}T00:00:00Z`) + n * DAY).toISOString().slice(0, 10);
const dated = (start, count) => Array.from({ length: count }, (_, n) => ({ id: `i${n}`, day: isoDay(start, n) }));

test('the lesson of a day is the entry the payload dates that day', () => {
  const days = dated('2026-11-30', 28);
  assert.equal(lessonOfTheDay(days, '2026-11-30').id, 'i0');
  assert.equal(lessonOfTheDay(days, '2026-12-07').id, 'i7');
  assert.equal(lessonOfTheDay(days, '2026-12-27').id, 'i27');
});

test('past its last day the list carries on with the entry shown longest ago', () => {
  // The fourth day replays the first entry, so that entry has just had its turn.
  const days = dated('2026-12-01', 4).map((entry, n) => (n === 3 ? { ...entry, id: 'i0' } : entry));
  const after = Array.from({ length: 7 }, (_, n) => lessonOfTheDay(days, isoDay('2026-12-05', n)).id);
  assert.deepEqual(after, ['i1', 'i2', 'i0', 'i1', 'i2', 'i0', 'i1']);
  assert.equal(lessonOfTheDay(days, '2026-11-20').id, 'i0', 'a day before the first shows the first');
});

test('the lesson is null with nothing to show or no day to look up', () => {
  assert.equal(lessonOfTheDay([], '2026-12-20'), null);
  assert.equal(lessonOfTheDay(undefined, '2026-12-20'), null);
  assert.equal(lessonOfTheDay(EN.lesson.techniques, 'not a day'), null);
  assert.equal(lessonOfTheDay([null], '2026-12-20'), null);
});

for (const [name, payload] of Object.entries(PAYLOADS)) {
  test(`${name}: the committed lesson lists hold one entry per day, in a row`, () => {
    for (const kind of ['techniques', 'concepts']) {
      const days = payload.lesson[kind];
      assert.deepEqual(days.map((entry) => entry.day), days.map((_, n) => isoDay(days[0].day, n)), kind);
      assert.equal(lessonOfTheDay(days, days[3].day), days[3], kind);
    }
  });
}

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
