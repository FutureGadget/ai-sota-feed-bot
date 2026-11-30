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

test("with today's settings a signup is exactly the pre-routing signup", () => {
  const env = FIXTURE.envs.today;
  const both = [{ id: 't-daily', subscription: 'opt_in' }, { id: 't-weekly', subscription: 'opt_in' }];
  const weekly = [{ id: 't-daily', subscription: 'opt_out' }, { id: 't-weekly', subscription: 'opt_in' }];
  assert.deepEqual(contactPlan({ locale: 'en', env }), { edition: 'en', segmentId: 'seg-general', topics: both, routing: false });
  assert.deepEqual(contactPlan({ locale: 'ko', weeklyOnly: true, env }), { edition: 'ko', segmentId: 'seg-ko', topics: weekly, routing: false });
  // A Russian signup before Russian email exists joins the English send, as before.
  assert.deepEqual(contactPlan({ locale: 'ru', env }), { edition: 'ru', segmentId: 'seg-general', topics: both, routing: false });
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

for (const envName of ['ru_routed', 'ru_and_us_routed', 'ru_own_segment_wins', 'ko_routed', 'today']) {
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
  const env = FIXTURE.envs.ru_and_us_routed;
  const routedIds = ['t-daily-ru', 't-weekly-ru', 't-daily-zh', 't-weekly-zh', 't-daily-us', 't-weekly-us'];
  for (const [locale, slot] of editions()) {
    const ids = contactPlan({ locale, slot, env }).topics.map((t) => t.id);
    for (const id of routedIds) assert.ok(ids.includes(id), `${editionKey(locale, slot)} lacks ${id}`);
  }
});
