// Home sections: the "Beyond today" zone after the Brief, and in the rail
// beside the top five "Today's lesson" (a technique and a concept) and the
// "Also new" index.
// Spec: docs/product-specs/home-sections.md.
//
// - /home-sections.json (pipeline/home_sections.py) holds what each section
//   shows; /home-sections-<code>.json is the same in another language.
// - window.llmDigestUpdates.status(id) (web/nav-updates.js) says what this
//   reader has opened; the `editorial:state` event says when that changed.
// - The home page hands over what only it knows through window.homeSectionsHost
//   (ui/templates/index.html).
//
// The rules (sectionState, sectionNews, lessonOfTheDay) and the markup builders are pure and
// exported for tests/test_home_sections_ui.mjs; mount() holds every DOM and
// storage access. Any failure leaves the page as it was.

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

export const CLOSED_KEY = 'ai_feed_home_sections_v1';
export const VIEWS_KEY = 'ai_feed_home_section_views_v1';

const DAY_MS = 86400000;
const IS_NEWS = new Set(['new', 'updated']);
// The radar tables and the field that dates a row.
const RADAR_TABLES = [['models', 'release_date'], ['skills', 'first_seen']];
// How far back the storyline timelines reach from the newest day shown.
const TIMELINE_DAYS = 21;
const VIEW_DWELL_MS = 1000;

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

// A link the payload may carry: a path on this site, never another origin.
export function sitePath(href) {
  return typeof href === 'string' && /^\/(?![/\\])/.test(href) ? href : '';
}

function httpsUrl(url) {
  return typeof url === 'string' && /^https:\/\/[^\s"'<>]+$/.test(url) ? url : '';
}

// ------------------------------------------------------------------- rules

// Exactly one state per section; the first rule that matches wins.
export function sectionState({ section, statuses, now, closedByHand }) {
  if (closedByHand) return 'closed';
  if (section.stale_collapses && now - Date.parse(section.updated_at) > 2 * section.period_days * DAY_MS) return 'stale';
  const tracked = section.tracked || [];
  // A status of null (catalog not loaded) is not 'seen', so the section stays open.
  if (tracked.length && tracked.every((id) => statuses[id] === 'seen')) return 'read';
  return 'open';
}

// A radar row is new when its day starts after the reader's last visit. A day
// has no hour, so a row dated on the day of that visit counts as seen: marking
// it would repeat on every visit that day.
function isNewRow(day, lastVisit) {
  return lastVisit > 0 && Date.parse(day) > lastVisit;
}

function newRowCounts(section, lastVisit) {
  return Object.fromEntries(RADAR_TABLES.map(([table, field]) => [
    table,
    (section[table]?.rows || []).filter((row) => isNewRow(row[field], lastVisit)).length,
  ]));
}

// How many of the things a section shows are new for this reader.
export function sectionNews({ section, statuses, lastVisit }) {
  const items = (section.tracked || []).filter((id) => IS_NEWS.has(statuses[id])).length;
  return items + Object.values(newRowCounts(section, lastVisit)).reduce((sum, n) => sum + n, 0);
}

// A day with no premiere replays an item at least this many days past its own.
export const LESSON_REPLAY_DAYS = 14;

function dayNumber(day) {
  return Math.floor(Date.parse(`${day}T00:00:00Z`) / DAY_MS);
}

// The reader's calendar day (YYYY-MM-DD) in their own time zone.
export function localDay(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

// The item every reader sees on `today`. `pool` is newest day first; an item
// premieres on its day plus its place among the items of that day, so a
// six-card edition of Dec 1 runs Dec 1 to Dec 6. A day with no premiere
// rotates through the items that premiered more than LESSON_REPLAY_DAYS ago,
// or through the whole pool when none did.
export function lessonOfTheDay(pool, today) {
  const items = (Array.isArray(pool) ? pool : []).filter((item) => /^\d{4}-\d{2}-\d{2}$/.test(item?.day || ''));
  const now = dayNumber(today);
  if (!items.length || !Number.isFinite(now)) return null;
  const places = new Map();
  const premieres = items.map((item) => {
    const place = places.get(item.day) || 0;
    places.set(item.day, place + 1);
    return dayNumber(item.day) + place;
  });
  const premiere = premieres.indexOf(now);
  if (premiere >= 0) return items[premiere];
  const archive = items.filter((_, i) => now - premieres[i] > LESSON_REPLAY_DAYS);
  const rotation = archive.length ? archive : items;
  return rotation[((now % rotation.length) + rotation.length) % rotation.length];
}

// ------------------------------------------------------------- formatting

// A day-only value is a UTC day and is shown as one: in local time a reader
// west of UTC would see the day before.
function dateLabel(value) {
  const text = String(value || '');
  const ms = Date.parse(text);
  if (!Number.isFinite(ms)) return '';
  const zone = /^\d{4}-\d{2}-\d{2}$/.test(text) ? { timeZone: 'UTC' } : {};
  return new Date(ms).toLocaleDateString(tr('format.dateLocale', 'en-US'), { month: 'short', day: 'numeric', ...zone });
}

function priceLabel(price) {
  if (!Number.isFinite(price)) return '-';
  return `$${price < 0.095 ? price.toFixed(3) : price.toFixed(2)}`;
}

function scoreLabel(score) {
  if (!Number.isFinite(score)) return '-';
  return Number.isInteger(score) ? String(score) : score.toFixed(1);
}

function starsLabel(stars) {
  if (!Number.isFinite(stars)) return '';
  return stars >= 1000 ? `${(stars / 1000).toFixed(1).replace(/\.0$/, '')}k` : String(stars);
}

function durationLabel(seconds) {
  const total = Math.round(Number(seconds));
  if (!Number.isFinite(total) || total <= 0) return '';
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

// Escaped text with `code` spans, which the Playbook cards carry.
function textHtml(value) {
  return esc(value).replace(/`([^`]+)`/g, '<code>$1</code>');
}

// ---------------------------------------------------------- shared markup

function linkAttrs(href, id, position) {
  return `href="${esc(href)}" data-hs-id="${esc(id)}" data-hs-pos="${position}"`;
}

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

function statusMark(status) {
  if (status === 'new') return `<span class="hs-new">${esc(tr('card.new', 'New'))}</span>`;
  if (status === 'updated') return `<span class="hs-new">${esc(tr('updates.updated', 'Updated'))}</span>`;
  return '';
}

function rowMark(day, ctx) {
  return isNewRow(day, ctx.lastVisit) ? statusMark('new') : '';
}

// ------------------------------------------------------- section bodies

function storylinesBody(section, ctx) {
  const items = section.items || [];
  const newest = Math.max(...items.flatMap((item) => (item.days || []).map((day) => Date.parse(day))).filter(Number.isFinite));
  const dots = (days) => days.map((day, i) => {
    const age = (newest - Date.parse(day)) / (TIMELINE_DAYS * DAY_MS);
    const x = Math.min(1, Math.max(0, 1 - age));
    return `<i class="hs-dot${i === days.length - 1 ? ' is-last' : ''}" style="--x:${x.toFixed(3)}"></i>`;
  }).join('');
  return `<div class="hs-sl">${items.map((item, i) => {
    const { attr, tag } = languageMarks(item);
    const news = item.whats_new ? `<span class="hs-sl-new"${attr}>${esc(item.whats_new)}</span>` : '';
    return `
      <a class="hs-sl-row" ${linkAttrs(itemHref(item), item.id, i + 1)}>
        <span class="hs-sl-top"><span class="hs-sl-label"${attr}>${esc(item.label)}</span>${statusMark(ctx.statuses[item.id])}${tag}</span>
        <span class="hs-sl-meta">${esc(tr('sections.storylineMeta', 'day {day} · {n} stories', { day: item.day_count || 1, n: item.item_count || 0 }))}</span>
        <span class="hs-tl" aria-hidden="true">${dots(item.days || [])}</span>
        ${news}
      </a>`;
  }).join('')}</div>`;
}

function tableSourceHtml(sources) {
  const names = sources.map((source) => {
    const url = httpsUrl(source.url);
    const name = esc(source.name);
    return url ? `<a ${linkAttrs(url, 'attribution', 0)} target="_blank" rel="noopener">${name}</a>` : name;
  }).join(', ');
  return esc(tr('sections.dataSource', 'Data: {sources}')).replace('{sources}', () => names);
}

function modelsTableHtml(models, ctx, firstPosition) {
  const rows = models.rows || [];
  const labels = [...new Set(rows.filter((row) => Number.isFinite(row.score)).map((row) => row.score_label).filter(Boolean))];
  const scoreHead = labels.length === 1 ? labels[0] : tr('sections.colScore', 'Score');
  const body = rows.map((row, i) => {
    const mixedLabel = labels.length > 1 && Number.isFinite(row.score) && row.score_label ? `<span class="hs-sub">${esc(row.score_label)}</span>` : '';
    return `
      <tr>
        <td><a ${linkAttrs(sitePath(row.href), row.name, firstPosition + i)}>${esc(row.name)}</a>${rowMark(row.release_date, ctx)}${row.organization ? `<span class="hs-sub">${esc(row.organization)}</span>` : ''}</td>
        <td class="hs-num hs-nowrap">${esc(dateLabel(row.release_date))}</td>
        <td class="hs-num hs-right">${esc(priceLabel(row.price_blended_per_1m))}</td>
        <td class="hs-num hs-right">${esc(scoreLabel(row.score))}${mixedLabel}</td>
      </tr>`;
  }).join('');
  return `
    <div class="hs-tbl">
      <h4 class="hs-tbl-h"><a ${linkAttrs(ctx.localHref(sitePath(models.href)), 'models', 0)}>${esc(tr('sections.models', 'Newest models'))}</a></h4>
      <table>
        <thead><tr><th scope="col">${esc(tr('sections.colModel', 'Model'))}</th><th scope="col">${esc(tr('sections.colReleased', 'Released'))}</th><th scope="col" class="hs-right">${esc(tr('sections.colPrice', '$/1M'))}</th><th scope="col" class="hs-right">${esc(scoreHead)}</th></tr></thead>
        <tbody>${body}</tbody>
      </table>
      ${(models.attribution || []).length ? `<p class="hs-source">${tableSourceHtml(models.attribution)}</p>` : ''}
    </div>`;
}

function skillsTableHtml(skills, ctx, firstPosition) {
  const body = (skills.rows || []).map((row, i) => `
      <tr>
        <td><a ${linkAttrs(sitePath(row.href), row.lead, firstPosition + i)}>${esc(row.lead)}</a>${rowMark(row.first_seen, ctx)}${row.first_seen ? `<span class="hs-sub">${esc(tr('sections.firstSeen', 'first seen {date}', { date: dateLabel(row.first_seen) }))}</span>` : ''}</td>
        <td>${esc(row.capability_label)}</td>
        <td class="hs-num hs-right">${esc(starsLabel(row.stars))}</td>
      </tr>`).join('');
  return `
    <div class="hs-tbl">
      <h4 class="hs-tbl-h"><a ${linkAttrs(ctx.localHref(sitePath(skills.href)), 'skills', 0)}>${esc(tr('sections.skills', 'Skills rising'))}</a></h4>
      <table>
        <thead><tr><th scope="col">${esc(tr('sections.colSkill', 'Skill repo'))}</th><th scope="col">${esc(tr('sections.colCapability', 'Capability'))}</th><th scope="col" class="hs-right">${esc(tr('sections.colStars', 'Stars'))}</th></tr></thead>
        <tbody>${body}</tbody>
      </table>
      <p class="hs-source">${esc(tr('sections.skillsSource', 'Data: GitHub stars, sampled every 6 hours'))}</p>
    </div>`;
}

function radarBody(section, ctx) {
  const models = section.models?.rows?.length ? modelsTableHtml(section.models, ctx, 1) : '';
  const skills = section.skills?.rows?.length ? skillsTableHtml(section.skills, ctx, 1 + (section.models?.rows?.length || 0)) : '';
  return `<div class="hs-radar hs-swipe">${models}${skills}</div>`;
}

// The video's still when the recap has a video, else its share card. YouTube
// answers a missing still with a small placeholder; settleStill() swaps in
// the share card named here, or drops the picture.
function weeklyMediaHtml(edition, href) {
  const card = sitePath(edition.image);
  const videoId = /^[A-Za-z0-9_-]{11}$/.test(edition.video?.youtube_id || '') ? edition.video.youtube_id : '';
  if (!videoId && !card) return '';
  const duration = videoId ? durationLabel(edition.video.duration_s) : '';
  const img = videoId
    ? `<img src="https://i.ytimg.com/vi/${videoId}/hqdefault.jpg" alt="" width="480" height="360" loading="lazy" decoding="async" data-hs-still${card ? ` data-hs-card="${esc(card)}"` : ''}>`
    : `<img src="${esc(card)}" alt="" width="1200" height="630" loading="lazy" decoding="async">`;
  return `
      <a class="hs-wk-media${videoId ? ' is-video' : ''}" ${linkAttrs(href, edition.id, 1)} tabindex="-1" aria-hidden="true">${img}${duration ? `<span class="hs-duration">${esc(duration)}</span>` : ''}</a>`;
}

function weeklyBody(section, ctx) {
  const edition = section.edition;
  const href = itemHref(edition);
  const { attr, tag } = languageMarks(edition);
  const count = Number.isFinite(edition.article_count)
    ? edition.article_count === 1
      ? tr('meta.storiesOne', '{n} story', { n: edition.article_count })
      : tr('meta.storiesMany', '{n} stories', { n: edition.article_count })
    : '';
  const media = weeklyMediaHtml(edition, href);
  return `
    <div class="hs-wk${media ? ' has-media' : ''}">${media}
      <div class="hs-wk-text">
        <h4 class="hs-wk-t"><a ${linkAttrs(href, edition.id, 1)}>${esc(tr('sections.dateRange', '{start} - {end}', { start: dateLabel(edition.start), end: dateLabel(edition.end) }))}</a>${statusMark(ctx.statuses[edition.id])}${tag}</h4>
        ${count ? `<p class="hs-kick">${esc(count)}</p>` : ''}
        <ol class="hs-wk-hl"${attr}>${(edition.highlights || []).map((line) => `<li>${esc(line)}</li>`).join('')}</ol>
      </div>
    </div>`;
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

function playbookBody(section, ctx) {
  const edition = section.edition;
  const href = itemHref(edition);
  const { attr, tag } = languageMarks(edition);
  const cards = edition.cards || [];
  const total = Number.isFinite(edition.card_count) ? edition.card_count : cards.length;
  const date = dateLabel(edition.date);
  const meta = total > cards.length
    ? tr('sections.playbookMeta', 'Edition of {date} · {shown} of {n} cards', { date, shown: cards.length, n: total })
    : tr('sections.playbookMetaAll', 'Edition of {date} · {n} cards', { date, n: total });
  const part = (label, text) => (text ? `<div><dt>${esc(label)}</dt><dd>${textHtml(text)}</dd></div>` : '');
  return `
    <p class="hs-kick hs-pb-ed"><a ${linkAttrs(href, edition.id, 0)}>${esc(meta)}</a>${statusMark(ctx.statuses[edition.id])}${tag}</p>
    <div class="hs-pb hs-swipe">${cards.map((card, i) => {
      const area = String(card.area || '');
      const effort = PLAYBOOK_EFFORTS[String(card.effort || '').toLowerCase()];
      return `
      <div class="hs-card"${attr}>
        <p class="hs-card-k"><span>${esc(PLAYBOOK_AREAS[area.toLowerCase()]?.() || area)}</span>${effort ? `<span class="hs-effort">${esc(tr('playbook.effortLevel', '{level} effort', { level: effort() }))}</span>` : ''}</p>
        <h4 class="hs-card-t"><a ${linkAttrs(href, edition.id, i + 1)}>${textHtml(card.title)}</a></h4>
        <dl class="hs-par">
          ${part(tr('sections.problem', 'Problem'), card.problem)}
          ${part(tr('sections.apply', 'Apply'), card.apply)}
          ${part(tr('sections.result', 'Result'), card.result)}
        </dl>
      </div>`;
    }).join('')}</div>`;
}

function mapBody(section, ctx) {
  return `<ol class="hs-log">${(section.items || []).map((item, i) => {
    const { attr, tag } = languageMarks(item);
    const entries = Number.isFinite(item.entry_count)
      ? item.entry_count === 1
        ? tr('sections.entriesOne', '{n} entry', { n: item.entry_count })
        : tr('sections.entriesMany', '{n} entries', { n: item.entry_count })
      : '';
    return `
      <li><a class="hs-log-row" ${linkAttrs(itemHref(item), item.id, i + 1)}>
        <span class="hs-log-date hs-num">${esc(dateLabel(item.date))}</span>
        <span class="hs-log-main">
          <span class="hs-log-top"><span class="hs-log-topic"${attr}>${esc(item.title)}</span>${statusMark(ctx.statuses[item.id])}${tag}</span>
          ${item.added ? `<span class="hs-log-add"><span class="hs-added">${esc(tr('sections.added', 'Added'))}</span> <span${attr}>${esc(item.added)}</span></span>` : ''}
        </span>
        ${entries ? `<span class="hs-log-n hs-num">${esc(entries)}</span>` : ''}
      </a></li>`;
  }).join('')}</ol>`;
}

function foundationsBody(section, ctx) {
  return `<div class="hs-fd">${(section.items || []).map((item, i) => {
    const { attr, tag } = languageMarks(item);
    const marks = `${statusMark(ctx.statuses[item.id])}${tag}`;
    return `
      <a class="hs-fd-row" ${linkAttrs(itemHref(item), item.id, i + 1)}>
        <span class="hs-fd-marks">${marks}</span>
        <span class="hs-fd-q"${attr}>${esc(item.question)}</span>
        ${item.summary ? `<span class="hs-fd-a"${attr}>${esc(item.summary)}</span>` : ''}
      </a>`;
  }).join('')}</div>`;
}

function communityBody(section, ctx) {
  const thread = section.thread;
  const href = itemHref(thread);
  const { attr, tag } = languageMarks(thread);
  const comment = thread.top_comment;
  // A daily thread is named for its day; a weekly one has no day of its own.
  const day = /:(\d{4}-\d{2}-\d{2})$/.exec(thread.id)?.[1] || section.updated_at;
  const score = (value) => (Number.isFinite(value) ? `<span class="hs-num">▲ ${esc(value)}</span>` : '');
  const comments = Number.isFinite(thread.comment_count)
    ? `<span class="hs-num">${esc(thread.comment_count === 1
      ? tr('sections.commentsOne', '{n} comment', { n: thread.comment_count })
      : tr('sections.commentsMany', '{n} comments', { n: thread.comment_count }))}</span>`
    : '';
  const stats = `${score(thread.score)}${comments}`;
  return `
    <div class="hs-cm">
      <p class="hs-kick"><span${attr}>${esc(thread.board)}</span><span class="hs-num">${esc(dateLabel(day))}</span>${statusMark(ctx.statuses[thread.id])}${tag}</p>
      <h4 class="hs-cm-t"${attr}><a ${linkAttrs(href, thread.id, 1)}>${esc(thread.title)}</a></h4>
      ${stats ? `<p class="hs-kick hs-cm-stats">${stats}</p>` : ''}
      ${comment?.body ? `
      <blockquote class="hs-quote"${attr}>
        <p>${esc(comment.body)}</p>
        <footer><span>${esc(comment.author)}</span>${score(comment.score)}<span>${esc(tr('sections.topComment', 'top comment'))}</span></footer>
      </blockquote>` : ''}
    </div>`;
}

// ---------------------------------------------------------------- registry
// One entry per section id: its name, the text of the link to its page, its
// body, and how the rail index counts what is new in it. A payload id with no
// entry here is skipped.
export const SECTIONS = {
  storylines: {
    name: () => tr('nav.storylines', 'Storylines'),
    more: () => tr('sections.moreStorylines', 'All storylines →'),
    count: (n) => tr('sections.countMoved', '{n} moved', { n }),
    body: storylinesBody,
  },
  radar: {
    name: () => tr('sections.radar', 'Model Radar and Skill Radar'),
    more: () => tr('sections.moreRadar', 'Open the radar →'),
    count: (n, section, lastVisit) => {
      const { models, skills } = newRowCounts(section, lastVisit);
      if (models && skills) return tr('sections.countNewRows', '{n} new', { n });
      if (skills) return skills === 1 ? tr('sections.countNewSkillsOne', '{n} new skill', { n: skills }) : tr('sections.countNewSkillsMany', '{n} new skills', { n: skills });
      return models === 1 ? tr('sections.countNewModelsOne', '{n} new model', { n: models }) : tr('sections.countNewModelsMany', '{n} new models', { n: models });
    },
    body: radarBody,
  },
  weekly: {
    name: () => tr('sections.weekly', 'This week'),
    more: () => tr('sections.moreWeekly', 'All weekly recaps →'),
    count: () => tr('sections.countRecap', 'new recap'),
    body: weeklyBody,
  },
  playbook: {
    name: () => tr('nav.playbook', 'Playbook'),
    more: () => tr('sections.morePlaybook', 'Full playbook →'),
    count: () => tr('sections.countEdition', 'new edition'),
    body: playbookBody,
  },
  map: {
    name: () => tr('nav.map', 'Agent Know-How'),
    more: () => tr('sections.moreMap', 'Open the map →'),
    count: (n) => tr('sections.countUpdated', '{n} updated', { n }),
    body: mapBody,
  },
  foundations: {
    name: () => tr('nav.foundations', 'Foundations'),
    more: () => tr('sections.moreFoundations', 'All concepts →'),
    count: (n) => tr('sections.countUpdated', '{n} updated', { n }),
    body: foundationsBody,
  },
  community: {
    name: () => tr('nav.community', 'Community'),
    more: () => tr('sections.moreCommunity', 'All threads →'),
    count: () => tr('sections.countThread', 'new thread'),
    body: communityBody,
  },
};

// The section's rhythm, by its period in days (config/home_sections.yaml).
const RHYTHMS = {
  0.25: () => tr('sections.rhythmSixHours', 'Every 6 hours'),
  1: () => tr('sections.rhythmDaily', 'Daily'),
  7: () => tr('sections.rhythmWeekly', 'Weekly'),
};

// Why a section shows as one line.
const REASONS = {
  closed: () => tr('sections.reasonClosed', 'closed'),
  stale: (section) => tr('sections.reasonStale', 'no update since {date}', { date: dateLabel(section.updated_at) }),
  read: () => tr('sections.reasonRead', 'you’re up to date'),
};

// ------------------------------------------------------------------- zone

// What the zone shows for one reader: each known section with its state, its
// count of news, and whether its module is open. `peeked` holds the sections
// the reader opened from their line for this page view.
export function zoneModel({ payload, statuses, now, lastVisit, closed, peeked }) {
  return (payload?.sections || []).filter((section) => Object.hasOwn(SECTIONS, section.id)).map((section) => {
    const state = sectionState({ section, statuses, now, closedByHand: Boolean(closed[section.id]) });
    return {
      section,
      state,
      news: sectionNews({ section, statuses, lastVisit }),
      shown: state === 'open' || peeked.has(section.id),
    };
  });
}

export function sectionElementId(id) {
  return `home-section-${id}`;
}

function toggleHtml(id, name, expanded) {
  const label = expanded
    ? tr('sections.collapseLabel', 'Collapse {name}', { name })
    : tr('sections.openLabel', 'Open {name}', { name });
  const text = expanded ? tr('sections.collapse', 'Collapse') : tr('sections.open', 'Open');
  return `<button type="button" class="hs-toggle" data-hs-toggle="${esc(id)}" aria-expanded="${expanded}" aria-controls="${sectionElementId(id)}-body" aria-label="${esc(label)}">${esc(text)}</button>`;
}

// One section: its module when shown, else one line that says why.
export function sectionHtml({ section, state, news, shown }, ctx) {
  const entry = SECTIONS[section.id];
  const id = sectionElementId(section.id);
  const name = entry.name();
  const heading = `<h3 class="hs-name" id="${id}-h" tabindex="-1">${esc(name)}</h3>`;
  const open = `<section class="hs-s hs-s-${esc(section.id)}`;
  if (!shown) {
    // A peeked section goes back to the line its state gives it.
    const reason = REASONS[state]?.(section) || '';
    return `${open} is-collapsed" id="${id}" data-section="${esc(section.id)}" aria-labelledby="${id}-h">
      ${heading}
      <p class="hs-why">${reason ? `<span>${esc(reason)}</span>` : ''}${news > 0 ? statusMark('new') : ''}</p>
      ${toggleHtml(section.id, name, false)}
      <div id="${id}-body" hidden></div>
    </section>`;
  }
  const rhythm = RHYTHMS[section.period_days]?.();
  const updated = ctx.relTime(section.updated_at);
  return `${open}" id="${id}" data-section="${esc(section.id)}" aria-labelledby="${id}-h">
      <header class="hs-sh">
        ${heading}
        <p class="hs-meta">${rhythm ? `<span>${esc(rhythm)}</span>` : ''}${updated ? `<span>${esc(tr('desk.updatedAgo', 'updated {when}', { when: updated }))}</span>` : ''}</p>
        <a class="hs-more" ${linkAttrs(ctx.localHref(sitePath(section.href)), 'header', 0)}>${esc(entry.more())}</a>
        ${toggleHtml(section.id, name, true)}
      </header>
      <div class="hs-body" id="${id}-body">${entry.body(section, ctx)}</div>
    </section>`;
}

export function headHtml() {
  return `<header class="hs-head">
      <h2 id="homeSectionsHead">${esc(tr('sections.title', 'Beyond today'))}</h2>
      <p>${esc(tr('sections.sub', 'Storylines, the radars, the recaps and the reference pages, newest first in each.'))}</p>
    </header>`;
}

// The rail's "Also new" index: one line per open section with something new
// for this reader. Nothing new: no index at all.
export function indexHtml(model, lastVisit) {
  const rows = model.filter((entry) => entry.state === 'open' && entry.news > 0);
  if (!rows.length) return '';
  return `
    <h2 class="fp-index-h" id="fpIndexHead">${esc(tr('sections.indexTitle', 'Also new'))}</h2>
    <p class="fp-index-sub">${esc(tr('sections.indexSub', 'New for you, further down this page.'))}</p>
    <ul class="fp-index-list">${rows.map(({ section, news }) => {
      const entry = SECTIONS[section.id];
      return `<li><a class="fp-index-row" href="#${sectionElementId(section.id)}" data-home-index-link="${esc(section.id)}"><span class="fp-index-name">${esc(entry.name())}</span><span class="fp-index-count">${esc(entry.count(news, section, lastVisit))}</span></a></li>`;
    }).join('')}</ul>`;
}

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
// in full. Either pool may be missing; with neither, no lesson at all.
export function lessonHtml(lesson, today, ctx) {
  const technique = lessonOfTheDay(lesson?.techniques, today);
  const concept = lessonOfTheDay(lesson?.concepts, today);
  return `${technique ? techniqueHtml(technique, ctx) : ''}${concept ? conceptHtml(concept) : ''}`;
}

// What Collapse or Open does to the reader's state. Opening a line shows the
// section for this page view; a section closed by hand also loses that flag.
// Collapse first undoes a peek; an open section gets the by-hand flag.
// `event` is the home_section_collapse value to report, or null.
export function toggled({ id, state, shown, closed, peeked }) {
  const nextClosed = { ...closed };
  const nextPeeked = new Set(peeked);
  let event = null;
  if (!shown) {
    nextPeeked.add(id);
    if (state === 'closed') {
      delete nextClosed[id];
      event = false;
    }
  } else if (state !== 'open') {
    nextPeeked.delete(id);
  } else {
    nextPeeked.delete(id);
    nextClosed[id] = true;
    event = true;
  }
  return { closed: nextClosed, peeked: nextPeeked, event };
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

function loadClosed() {
  const closed = readJson(CLOSED_KEY).closed;
  return closed && typeof closed === 'object' && !Array.isArray(closed) ? closed : {};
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

const sectionView = (el) => ({ key: el.dataset.section, event: 'home_section_view', props: { section: el.dataset.section } });

function lessonView(el) {
  const kind = el.dataset.lesson;
  return { key: `lesson:${kind}`, event: 'home_lesson_view', props: { kind, id: el.querySelector('[data-lesson-id]')?.dataset.lessonId } };
}

// See weeklyMediaHtml(). Load and error do not bubble, hence the capture phase.
function settleStill(event) {
  const img = event.target;
  if (!(img instanceof HTMLImageElement) || !img.hasAttribute('data-hs-still')) return;
  if (event.type === 'load' && img.naturalWidth > 120) return;
  const media = img.closest('.hs-wk-media');
  const card = img.dataset.hsCard;
  img.removeAttribute('data-hs-still');
  if (card) {
    media.classList.remove('is-video');
    media.querySelector('.hs-duration')?.remove();
    img.width = 1200;
    img.height = 630;
    img.src = card;
  } else {
    media.closest('.hs-wk').classList.remove('has-media');
    media.remove();
  }
}

// The payload as the page fetched it, or null when it is not one this module reads.
export function parsePayload(payload) {
  return payload?.version === 1 && Array.isArray(payload.sections) ? payload : null;
}

// host (ui/templates/index.html): { payload (a promise of the parsed JSON or
// null), lastVisit, relTime(iso), localHref(path), capture(event, props),
// onDefaultView() }.
export function mount(host) {
  const zone = document.getElementById('homeSections');
  if (!zone) return;
  const ctx = { statuses: {}, lastVisit: host.lastVisit, relTime: host.relTime, localHref: host.localHref };
  const drawn = new Map();
  // What each rail slot holds, so an unchanged slot is not rewritten.
  const filled = { lesson: { slot: null, html: '' }, index: { slot: null, html: '' } };
  const observeViews = watchViews(host.capture, sectionView);
  const observeLesson = watchViews(host.capture, lessonView);
  let payload = null;
  let model = [];
  let closed = loadClosed();
  let peeked = new Set();

  // Writes `html` into the rail slot `name`; true when it changed.
  function fill(name, selector, html) {
    const slot = document.querySelector(selector);
    if (!slot) return false;
    if (filled[name].slot === slot && filled[name].html === html) return false;
    filled[name] = { slot, html };
    slot.innerHTML = html;
    slot.hidden = !html;
    return true;
  }

  // The zone, the lesson and the index show on the default view only. The
  // rail is part of the feed list, which the page rebuilds, so its slots are
  // filled in again after each rebuild.
  function sync() {
    if (!payload) return;
    const visible = host.onDefaultView();
    zone.hidden = !visible;
    const lesson = visible ? lessonHtml(payload.lesson, localDay(new Date()), ctx) : '';
    if (fill('lesson', '[data-home-lesson]', lesson)) {
      observeLesson([...document.querySelectorAll('[data-home-lesson] [data-lesson]')]);
    }
    fill('index', '[data-home-index]', visible ? indexHtml(model, host.lastVisit) : '');
  }

  // Only a section whose markup changed is replaced, so a re-render keeps the
  // reader's focus and sideways scroll in the others.
  function render() {
    if (!payload) return;
    const tracked = payload.sections.flatMap((section) => section.tracked || []);
    ctx.statuses = Object.fromEntries(tracked.map((id) => [id, window.llmDigestUpdates?.status(id) ?? null]));
    model = zoneModel({ payload, statuses: ctx.statuses, now: Date.now(), lastVisit: host.lastVisit, closed, peeked });
    if (!zone.classList.contains('hs-live')) {
      zone.innerHTML = headHtml();
      zone.classList.add('hs-live');
      drawn.clear();
    }
    for (const entry of model) {
      const html = sectionHtml(entry, ctx);
      if (drawn.get(entry.section.id) === html) continue;
      drawn.set(entry.section.id, html);
      const current = document.getElementById(sectionElementId(entry.section.id));
      if (current) current.outerHTML = html;
      else zone.insertAdjacentHTML('beforeend', html);
    }
    observeViews([...zone.querySelectorAll('.hs-s:not(.is-collapsed)')]);
    sync();
  }

  zone.addEventListener('click', (event) => {
    const button = event.target.closest('button[data-hs-toggle]');
    if (button) {
      const entry = model.find((item) => item.section.id === button.dataset.hsToggle);
      if (!entry) return;
      const next = toggled({ id: entry.section.id, state: entry.state, shown: entry.shown, closed, peeked });
      closed = next.closed;
      peeked = next.peeked;
      if (next.event !== null) {
        writeJson(CLOSED_KEY, { closed });
        host.capture('home_section_collapse', { section: entry.section.id, collapsed: next.event });
      }
      render();
      zone.querySelector(`button[data-hs-toggle="${entry.section.id}"]`)?.focus();
      return;
    }
    const link = event.target.closest('a[data-hs-id]');
    const section = link?.closest('[data-section]');
    if (section) {
      host.capture('home_section_click', { section: section.dataset.section, id: link.dataset.hsId, position: Number(link.dataset.hsPos) });
    }
  });
  zone.addEventListener('load', settleStill, true);
  zone.addEventListener('error', settleStill, true);

  document.addEventListener('click', (event) => {
    const lessonLink = event.target.closest?.('a[data-lesson-id]');
    if (lessonLink) {
      const kind = lessonLink.closest('[data-lesson]')?.dataset.lesson;
      host.capture('home_lesson_click', { kind, id: lessonLink.dataset.lessonId, target: lessonLink.dataset.lessonTarget });
      return;
    }
    const link = event.target.closest?.('a[data-home-index-link]');
    if (!link) return;
    const id = link.dataset.homeIndexLink;
    host.capture('home_index_click', { section: id });
    const target = document.getElementById(sectionElementId(id));
    if (!target) return;
    event.preventDefault();
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    target.scrollIntoView({ behavior: calm ? 'auto' : 'smooth', block: 'start' });
    target.querySelector('.hs-name')?.focus({ preventScroll: true });
  });

  document.addEventListener('editorial:state', render);
  window.addEventListener('storage', (event) => {
    if (event.key !== CLOSED_KEY) return;
    closed = loadClosed();
    render();
  });

  window.homeSections = { sync };
  Promise.resolve(host.payload).then((loaded) => {
    payload = parsePayload(loaded);
    render();
  }).catch(() => {});
}

if (typeof document !== 'undefined' && globalThis.homeSectionsHost) mount(globalThis.homeSectionsHost);
