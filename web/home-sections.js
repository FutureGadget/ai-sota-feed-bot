// The home page's rail lesson ("Try this today" and "Concept of the day"), the
// Agent Know-How topics a search finds, and when the row "What are you trying to fix?" shows and is counted.
// Spec: docs/product-specs/home-sections.md.
//
// - pipeline/home_sections.py writes the row into the page and the lesson's
//   days into /home-sections.json (/home-sections-<code>.json per language).
// - The home page hands over what only it knows through window.homeSectionsHost
//   (ui/templates/index.html).
//
// The rules and the markup builders are pure and exported for
// tests/test_home_sections_ui.mjs; mount() holds every DOM and storage access.
// Any failure leaves the page as it was.

// UI text comes from the page's dictionary (the global t(), written by
// pipeline/render_home.py). tests/test_ui_dictionary.py pins every English
// fallback to config/ui/en.json.
const tr = (key, fallback, vars) => {
  // t() answers a key it lacks with the key. An older copy of the page lacks
  // the keys added since it was built, so the English text stands in.
  const found = typeof globalThis.t === 'function' ? globalThis.t(key) : key;
  const text = found === key ? fallback : found;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

export const VIEWS_KEY = 'ai_feed_home_section_views_v1';

const DAY_MS = 86400000;
const VIEW_DWELL_MS = 1000;

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// A link the payload may carry: a path on this site, never another origin.
export function sitePath(href) {
  return typeof href === 'string' && /^\/(?![/\\])/.test(href) ? href : '';
}

function dayNumber(day) {
  return Math.floor(Date.parse(`${day}T00:00:00Z`) / DAY_MS);
}

// The reader's calendar day (YYYY-MM-DD) in their own time zone.
export function localDay(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

// The lesson entry of `today`. `days` is the payload's list, one entry per
// day in a row from its first `day` (pipeline/home_sections.py lays it out,
// so every reader sees the same entry on a day). Past the last day it holds,
// the list carries on as the build would with no new item: each entry in
// turn, the one shown longest ago first.
export function lessonOfTheDay(days, today) {
  if (!Array.isArray(days) || !days.length) return null;
  const offset = dayNumber(today) - dayNumber(days[0]?.day);
  if (!Number.isFinite(offset)) return null;
  if (offset < days.length) return days[Math.max(offset, 0)];
  const turns = new Map();
  for (const entry of days) {
    turns.delete(entry.id);
    turns.set(entry.id, entry);
  }
  return [...turns.values()][(offset - days.length) % turns.size];
}

// Escaped text with `code` spans, which the Playbook cards carry.
function textHtml(value) {
  return esc(value).replace(/`([^`]+)`/g, '<code>$1</code>');
}

// ---------------------------------------------------------- shared markup

// The item's page in this page's language where that page exists.
function itemHref(item) {
  return sitePath(item.localized_href) || sitePath(item.href);
}

// An item the translator has not reached shows in English on a translated
// page: the attribute tells browsers and screen readers, the tag the reader.
function languageMarks(item) {
  if (item.lang !== 'en') return { attr: '', tag: '' };
  return {
    attr: ' lang="en"',
    tag: `<span class="hs-tag" title="${esc(tr('card.englishTitle', 'Not translated yet, shown in English'))}">${esc(tr('card.englishTag', 'English'))}</span>`,
  };
}

// The Playbook's own area and effort tags, labelled as its page labels them.
const PLAYBOOK_AREAS = {
  'memory': () => tr('playbook.area.memory', 'Memory'),
  'tool use': () => tr('playbook.area.toolUse', 'Tool use'),
  'orchestration': () => tr('playbook.area.orchestration', 'Orchestration'),
  'evals': () => tr('playbook.area.evals', 'Evals'),
  'reliability': () => tr('playbook.area.reliability', 'Reliability'),
  'cost & latency': () => tr('playbook.area.cost', 'Cost & latency'),
  'safety': () => tr('playbook.area.safety', 'Safety'),
  'retrieval': () => tr('playbook.area.retrieval', 'Retrieval'),
};
const PLAYBOOK_EFFORTS = {
  low: () => tr('playbook.effortLow', 'low'),
  medium: () => tr('playbook.effortMedium', 'medium'),
  high: () => tr('playbook.effortHigh', 'high'),
};

// ----------------------------------------------------------------- lesson

function lessonLink(href, item, target, cls, inner, attr = '') {
  return `<a${cls ? ` class="${cls}"` : ''} href="${esc(href)}" data-lesson-id="${esc(item.id)}" data-lesson-target="${target}"${attr}>${inner}</a>`;
}

function lessonKicker(id, label, source) {
  return `<div class="fp-ls-k"><h2 id="${id}">${esc(label)}</h2><span class="fp-ls-src">${esc(source)}</span></div>`;
}

function techniqueHtml(item, ctx) {
  const { attr, tag } = languageMarks(item);
  const area = String(item.area || '');
  const effort = PLAYBOOK_EFFORTS[String(item.effort || '').toLowerCase()];
  const source = [
    tr('nav.playbook', 'Playbook'),
    PLAYBOOK_AREAS[area.toLowerCase()]?.() || area,
    effort ? tr('playbook.effortLevel', '{level} effort', { level: effort() }) : '',
  ].filter(Boolean).join(' · ');
  const part = (label, text, cls = '') => `<dt>${esc(label)}</dt><dd${cls}${attr}>${textHtml(text)}</dd>`;
  return `
    <section class="fp-ls" data-lesson="technique" aria-labelledby="fpLessonTry">
      ${lessonKicker('fpLessonTry', tr('lesson.try', 'Try this today'), source)}
      <h3 class="fp-ls-t">${lessonLink(itemHref(item), item, 'title', '', textHtml(item.title), attr)}${tag}</h3>
      <dl class="fp-ls-par">
        ${part(tr('sections.problem', 'Problem'), item.problem)}
        ${part(tr('sections.apply', 'Apply'), item.apply, ' class="fp-ls-apply"')}
        ${part(tr('sections.result', 'Result'), item.result)}
      </dl>
      ${lessonLink(ctx.localHref('/playbook'), item, 'more', 'fp-ls-more', esc(tr('lesson.tryMore', 'More techniques →')))}
    </section>`;
}

function conceptHtml(item) {
  const { attr, tag } = languageMarks(item);
  const href = itemHref(item);
  return `
    <section class="fp-ls" data-lesson="concept" aria-labelledby="fpLessonConcept">
      ${lessonKicker('fpLessonConcept', tr('lesson.concept', 'Concept of the day'), tr('nav.foundations', 'Foundations'))}
      <h3 class="fp-ls-t">${lessonLink(href, item, 'title', '', esc(item.question), attr)}${tag}</h3>
      ${item.summary ? `<p class="fp-ls-a"${attr}>${esc(item.summary)}</p>` : ''}
      ${lessonLink(href, item, 'more', 'fp-ls-more', esc(tr('lesson.conceptMore', 'Read the explanation →')))}
    </section>`;
}

// The rail's "Today's lesson": the technique and the concept of `today`, each
// in full. Either list may be missing; with neither, no lesson at all.
export function lessonHtml(lesson, today, ctx) {
  const technique = lessonOfTheDay(lesson?.techniques, today);
  const concept = lessonOfTheDay(lesson?.concepts, today);
  return `${technique ? techniqueHtml(technique, ctx) : ''}${concept ? conceptHtml(concept) : ''}`;
}

// ----------------------------------------------------------------- search

const TOPICS_SHOWN = 5;
// Chinese has no spaces and Korean joins particles to words, so there a word
// may start anywhere in the text.
const CJK = /[\p{Script=Han}\p{Script=Hangul}]/u;
// Words that say nothing about a topic; a search for only these finds none.
const STOP_WORDS = new Set('a an and are for how i in is it my of on the to why with'.split(' '));
const wordsOf = (value) => String(value || '').toLowerCase().replace(/[’']/g, '').match(/[\p{L}\p{N}]+/gu) || [];

// The topics whose words hold every word of the search. A typed word matches
// the start of a word, and a final "s" is ignored ("agents forget").
export function matchTopics(topics, query) {
  const typed = wordsOf(query).filter((word) => !STOP_WORDS.has(word));
  if (!Array.isArray(topics) || typed.join('').length < (CJK.test(query) ? 2 : 3)) return [];
  return topics.filter((topic) => {
    const words = wordsOf(topic.words);
    return typed.every((word) => {
      if (CJK.test(word)) return words.some((w) => w.includes(word));
      const stem = word.length > 3 ? word.replace(/s$/, '') : word;
      return words.some((w) => w.startsWith(stem));
    });
  });
}

export function topicsHtml(topics, query, ctx) {
  const found = matchTopics(topics, query);
  if (!found.length) return '';
  const links = found.slice(0, TOPICS_SHOWN).map((topic, i) => {
    const { attr, tag } = languageMarks(topic);
    return `<li><a href="${esc(itemHref(topic))}" data-search-topic="${esc(topic.id)}" data-search-topic-pos="${i + 1}"${attr}>${esc(topic.title)}</a>${tag}</li>`;
  }).join('');
  return `<nav class="search-topics" aria-labelledby="searchTopicsHead">
      <h2 id="searchTopicsHead">${esc(tr('search.topics', 'Agent Know-How topics for “{q}”', { q: query }))}</h2>
      <ul>${links}</ul>
      <a class="search-topics-all" href="${esc(ctx.localHref('/map'))}">${esc(tr('problems.all', 'All Agent Know-How topics →'))}</a>
    </nav>`;
}

// ------------------------------------------------------------------ browser


function readJson(key) {
  try {
    const value = JSON.parse(localStorage.getItem(key) || 'null');
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch {
    return {};
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {}
}

// A view event goes out at most once per key per UTC day in this browser.
// The log keeps the key name `sections` it had before the lesson shared it.
function recordView({ key, event, props }, capture) {
  const today = new Date().toISOString().slice(0, 10);
  const log = readJson(VIEWS_KEY);
  const seen = log.day === today && log.sections && typeof log.sections === 'object' ? log.sections : {};
  if (seen[key]) return;
  writeJson(VIEWS_KEY, { day: today, sections: { ...seen, [key]: true } });
  capture(event, props);
}

// An element counts as seen after it holds half of itself, or half of the
// screen when it is taller than the screen, in view for one unbroken second.
// `describe(el)` names its view: { key, event, props }.
function watchViews(capture, describe) {
  if (!('IntersectionObserver' in window)) return () => {};
  const timers = new Map();
  const stop = (key) => {
    clearTimeout(timers.get(key));
    timers.delete(key);
  };
  const observer = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      const view = describe(entry.target);
      const screen = entry.rootBounds?.height || window.innerHeight;
      const inView = entry.isIntersecting && (entry.intersectionRatio >= 0.5 || entry.intersectionRect.height >= screen / 2);
      if (!inView) stop(view.key);
      else if (!timers.has(view.key)) {
        timers.set(view.key, setTimeout(() => {
          timers.delete(view.key);
          recordView(view, capture);
        }, VIEW_DWELL_MS));
      }
    }
  }, { threshold: Array.from({ length: 21 }, (_, i) => i / 20) });
  // Called after each render with the elements on the page now.
  return (elements) => {
    observer.disconnect();
    const shown = new Set(elements.map((el) => describe(el).key));
    for (const key of [...timers.keys()]) if (!shown.has(key)) stop(key);
    for (const el of elements) observer.observe(el);
  };
}

const problemsView = () => ({ key: 'problems', event: 'home_section_view', props: { section: 'problems' } });

function lessonView(el) {
  const kind = el.dataset.lesson;
  return { key: `lesson:${kind}`, event: 'home_lesson_view', props: { kind, id: el.querySelector('[data-lesson-id]')?.dataset.lessonId } };
}

// The payload as the page fetched it, or null when it is not one this module reads.
export function parsePayload(payload) {
  return payload?.version === 2 && Array.isArray(payload.problems) ? payload : null;
}

// host (ui/templates/index.html): { payload (a promise of the parsed JSON or
// null), localHref(path), capture(event, props), onDefaultView() }.
export function mount(host) {
  const zone = document.getElementById('homeSections');
  if (!zone) return;
  const topicsSlot = document.getElementById('searchTopics');
  const ctx = { localHref: host.localHref };
  const observeProblems = watchViews(host.capture, problemsView);
  const observeLesson = watchViews(host.capture, lessonView);
  // What the rail slot holds, so an unchanged slot is not rewritten.
  let filled = { slot: null, html: '' };
  let topicsShown = '';
  // The row's heading while a link to it holds the page there: the feed above
  // it is drawn after the browser would have jumped. The reader's first touch
  // lets go.
  let heading = host.problemsLinked ? document.getElementById('homeProblemsHead') : null;
  if (heading) {
    for (const type of ['wheel', 'touchstart', 'pointerdown', 'keydown']) {
      addEventListener(type, () => { heading = null; }, { once: true, passive: true });
    }
  }
  let payload = null;

  // The lesson shows on the default view only, and so does the row, except to
  // a reader whose search found no story or who followed the footer's link to
  // it. The rail is part of the feed list, which the page rebuilds, so its
  // slot is filled in again after each rebuild.
  function sync() {
    const visible = host.onDefaultView();
    const { query, empty } = host.search();
    zone.hidden = !(visible || (query ? empty : host.problemsLinked));
    if (heading) heading.scrollIntoView();
    if (topicsSlot) {
      const found = query && payload ? topicsHtml(payload.topics, query, ctx) : '';
      if (topicsShown !== found) topicsSlot.innerHTML = topicsShown = found;
      topicsSlot.hidden = !found;
    }
    const slot = document.querySelector('[data-home-lesson]');
    if (!payload || !slot) return;
    const html = visible ? lessonHtml(payload.lesson, localDay(new Date()), ctx) : '';
    if (filled.slot === slot && filled.html === html) return;
    filled = { slot, html };
    slot.innerHTML = html;
    slot.hidden = !html;
    observeLesson([...slot.querySelectorAll('[data-lesson]')]);
  }

  zone.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-problem]');
    if (link) host.capture('home_section_click', { section: 'problems', id: link.dataset.problem, position: Number(link.dataset.problemPos) });
  });
  topicsSlot?.addEventListener('click', (event) => {
    const link = event.target.closest('a[data-search-topic]');
    if (link) host.capture('home_search_topic_click', { id: link.dataset.searchTopic, position: Number(link.dataset.searchTopicPos) });
  });
  document.addEventListener('click', (event) => {
    const link = event.target.closest?.('[data-home-lesson] a[data-lesson-id]');
    if (!link) return;
    const kind = link.closest('[data-lesson]')?.dataset.lesson;
    host.capture('home_lesson_click', { kind, id: link.dataset.lessonId, target: link.dataset.lessonTarget });
  });

  window.aiFeedHomeSections = { sync };
  observeProblems([...zone.querySelectorAll('.home-problems')]);
  sync();
  Promise.resolve(host.payload).then((loaded) => {
    payload = parsePayload(loaded);
    sync();
  }).catch(() => {});
}

if (typeof document !== 'undefined' && globalThis.homeSectionsHost) mount(globalThis.homeSectionsHost);
