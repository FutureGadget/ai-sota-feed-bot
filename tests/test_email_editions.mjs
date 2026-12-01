// lib/email-editions.js: the same delivery as publish/email_editions.py (shared
// fixture), and signups that never land a reader in another edition's send.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { contactPlan, delivery, editionKey, editions } from '../lib/email-editions.js';

const FIXTURE = JSON.parse(readFileSync(new URL('./fixtures/email_editions.json', import.meta.url), 'utf8'));

test('delivery matches the shared fixture', () => {
  for (const c of FIXTURE.delivery) {
    assert.deepEqual(delivery(c.kind, c.locale, c.slot, FIXTURE.envs[c.env]), c.expect, JSON.stringify(c));
  }
});

test('a signup opts in to its own edition and out of every other', () => {
  const env = FIXTURE.envs.today;
  const langs = ['t-daily-ko', 't-weekly-ko', 't-daily-ru', 't-weekly-ru', 't-daily-zh', 't-weekly-zh'];
  const choices = (plan) => Object.fromEntries(plan.topics.map((t) => [t.id, t.subscription]));
  const en = contactPlan({ locale: 'en', env });
  assert.equal(en.segmentId, 'seg-general');
  assert.deepEqual(choices(en), { 't-daily': 'opt_in', 't-weekly': 'opt_in', ...Object.fromEntries(langs.map((t) => [t, 'opt_out'])) });
  const ko = contactPlan({ locale: 'ko', weeklyOnly: true, env });
  assert.equal(ko.segmentId, 'seg-general');
  assert.deepEqual(
    { ...choices(ko) },
    { 't-daily': 'opt_out', 't-weekly': 'opt_out', 't-daily-ko': 'opt_out', 't-weekly-ko': 'opt_in',
      't-daily-ru': 'opt_out', 't-weekly-ru': 'opt_out', 't-daily-zh': 'opt_out', 't-weekly-zh': 'opt_out' },
  );
  // A leftover per-language segment secret changes nothing.
  assert.deepEqual(contactPlan({ locale: 'ko', env: FIXTURE.envs.stale_segment_secrets }).segmentId, 'seg-general');
  // English only: a Korean signup joins the English send.
  const only = contactPlan({ locale: 'ko', env: FIXTURE.envs.english_only });
  assert.deepEqual(only, { edition: 'ko', segmentId: 'seg-general', topics: [
    { id: 't-daily', subscription: 'opt_in' }, { id: 't-weekly', subscription: 'opt_in' }], routing: false });
  // The legacy single topic still works when the per-kind ids are unset.
  assert.deepEqual(contactPlan({ locale: 'en', env: { EMAIL_SEGMENT_ID: 's', EMAIL_TOPIC_ID: 'legacy' } }).topics, [
    { id: 'legacy', subscription: 'opt_in' },
  ]);
});

// Who receives a broadcast: everyone in its segment who did not opt out of its
// topic (Resend's rule). A contact with no choice for a topic is counted as a
// recipient here, the worst case for an unknown default.
function receives(plan, route) {
  if (!route || plan.segmentId !== route.segment) return false;
  if (!route.topic) return true;
  const choice = plan.topics.find((t) => t.id === route.topic);
  return !choice || choice.subscription !== 'opt_out';
}

for (const envName of ['english_only', 'today', 'with_us', 'stale_segment_secrets']) {
  test(`${envName}: every signup gets its own edition and no other`, () => {
    const env = FIXTURE.envs[envName];
    for (const [locale, slot] of editions()) {
      const own = delivery('daily', locale, slot, env);
      if (!own) continue;
      for (const weeklyOnly of [false, true]) {
        const plan = contactPlan({ locale, slot, weeklyOnly, env });
        for (const kind of ['daily', 'weekly']) {
          for (const [otherLocale, otherSlot] of editions()) {
            const route = delivery(kind, otherLocale, otherSlot, env);
            const same = editionKey(otherLocale, otherSlot) === editionKey(locale, slot);
            const want = same && !(weeklyOnly && kind === 'daily');
            assert.equal(
              receives(plan, route),
              want,
              `${envName}: ${editionKey(locale, slot)} signup${weeklyOnly ? ' (weekly only)' : ''} vs ${kind} ${editionKey(otherLocale, otherSlot)}`,
            );
          }
        }
      }
    }
  });
}

test('every signup sets an explicit choice for every routed topic', () => {
  const env = FIXTURE.envs.with_us;
  const routedIds = ['t-daily-ko', 't-weekly-ko', 't-daily-ru', 't-weekly-ru', 't-daily-zh', 't-weekly-zh', 't-daily-us', 't-weekly-us'];
  for (const [locale, slot] of editions()) {
    const ids = contactPlan({ locale, slot, env }).topics.map((t) => t.id);
    for (const id of routedIds) assert.ok(ids.includes(id), `${editionKey(locale, slot)} lacks ${id}`);
  }
});
