// Which Resend segment and topics deliver each email edition. The same rule as
// publish/email_editions.py (tests/fixtures/email_editions.json holds the cases
// both must agree on).
//
// An edition is a language plus a send time: en (23:00 UTC), ko, ru, en_us
// (11:30 UTC). An edition with its own segment (en and ko today) works as it
// always has: its segment plus the shared daily/weekly topics. An edition with
// no segment but both of its own topics configured is topic-routed: its readers
// join the default segment, opt out of the shared topics, and opt in to the
// edition's own pair. With neither, the edition is not delivered.
import { DEFAULT_LOCALE, LOCALES, getLocale } from './locales.js';

const KINDS = ['daily', 'weekly'];
const SHARED_TOPIC_ENV = { daily: 'EMAIL_TOPIC_ID_DAILY', weekly: 'EMAIL_TOPIC_ID_WEEKLY' };
const LEGACY_TOPIC_ENV = 'EMAIL_TOPIC_ID';
const US_SEGMENT_ENV = 'EMAIL_SEGMENT_ID_EN_US';
const US_TOPIC_ENV = { daily: 'EMAIL_TOPIC_ID_DAILY_EN_US', weekly: 'EMAIL_TOPIC_ID_WEEKLY_EN_US' };

const read = (env, name) => (name ? String(env[name] || '').trim() : '');

export function editionKey(locale, slot = 'kst') {
  return slot === 'kst' ? locale : `${locale}_${slot}`;
}

export function editions() {
  return [...LOCALES.map((c) => [c, 'kst']), [DEFAULT_LOCALE, 'us']];
}

export function ownSegment(locale, slot = 'kst', env = process.env) {
  if (slot === 'us') return locale === DEFAULT_LOCALE ? read(env, US_SEGMENT_ENV) : '';
  return (getLocale(locale).email.segment_env || []).map((n) => read(env, n)).find(Boolean) || '';
}

export function routedTopics(locale, slot = 'kst', env = process.env) {
  const names = slot === 'us' ? (locale === DEFAULT_LOCALE ? US_TOPIC_ENV : {}) : getLocale(locale).email.topic_env || {};
  const ids = Object.fromEntries(KINDS.map((k) => [k, read(env, names[k])]));
  return KINDS.every((k) => ids[k]) ? ids : {};
}

export function sharedTopic(kind, env = process.env) {
  return read(env, SHARED_TOPIC_ENV[kind]) || read(env, LEGACY_TOPIC_ENV);
}

export function delivery(kind, locale, slot = 'kst', env = process.env) {
  const segment = ownSegment(locale, slot, env);
  if (segment) return { segment, topic: sharedTopic(kind, env), routed: false };
  const topics = routedTopics(locale, slot, env);
  const fallback = ownSegment(DEFAULT_LOCALE, 'kst', env);
  if (topics.daily && fallback) return { segment: fallback, topic: topics[kind], routed: true };
  return null;
}

export function deliverable(locale, slot = 'kst', env = process.env) {
  return delivery('daily', locale, slot, env) !== null;
}

// edition key -> { daily, weekly } for every topic-routed edition configured.
export function allRoutedTopicIds(env = process.env) {
  const out = {};
  for (const [locale, slot] of editions()) {
    if (ownSegment(locale, slot, env)) continue;
    const topics = routedTopics(locale, slot, env);
    if (topics.daily) out[editionKey(locale, slot)] = topics;
  }
  return out;
}

// The segment and topic choices a signup for one edition writes. With no
// topic-routed edition configured this is exactly the pre-routing signup:
// the edition's segment (or the default one) and the shared topics.
export function contactPlan({ locale, slot = 'kst', weeklyOnly = false, env = process.env }) {
  const edition = editionKey(locale, slot);
  const routed = allRoutedTopicIds(env);
  const mine = routed[edition];
  const dailyTopic = read(env, SHARED_TOPIC_ENV.daily);
  const weeklyTopic = read(env, SHARED_TOPIC_ENV.weekly);
  const legacyTopic = read(env, LEGACY_TOPIC_ENV);
  const shared = [];
  const topics = [];
  if (dailyTopic) shared.push([dailyTopic, weeklyOnly ? 'opt_out' : 'opt_in']);
  if (weeklyTopic) shared.push([weeklyTopic, 'opt_in']);
  if (!shared.length && legacyTopic) shared.push([legacyTopic, 'opt_in']);
  let segmentId;
  if (mine) {
    segmentId = ownSegment(DEFAULT_LOCALE, 'kst', env);
    for (const [id] of shared) topics.push({ id, subscription: 'opt_out' });
    topics.push({ id: mine.daily, subscription: weeklyOnly ? 'opt_out' : 'opt_in' });
    topics.push({ id: mine.weekly, subscription: 'opt_in' });
  } else {
    segmentId = ownSegment(locale, slot, env) || ownSegment(DEFAULT_LOCALE, 'kst', env);
    for (const [id, subscription] of shared) topics.push({ id, subscription });
  }
  for (const [key, ids] of Object.entries(routed)) {
    if (key === edition) continue;
    topics.push({ id: ids.daily, subscription: 'opt_out' }, { id: ids.weekly, subscription: 'opt_out' });
  }
  return { edition, segmentId, topics, routing: Object.keys(routed).length > 0 };
}
