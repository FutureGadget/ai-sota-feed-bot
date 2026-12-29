import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';


const source = fs.readFileSync(new URL('../web/subscribe.html', import.meta.url), 'utf8');

function extractFunction(name, text = source) {
  const asyncStart = text.indexOf(`async function ${name}(`);
  const start = asyncStart === -1 ? text.indexOf(`function ${name}(`) : asyncStart;
  assert.notEqual(start, -1, `missing ${name}`);
  const brace = text.indexOf(') {', start) + 2;
  let depth = 0;
  for (let index = brace; index < text.length; index += 1) {
    if (text[index] === '{') depth += 1;
    if (text[index] === '}') depth -= 1;
    if (depth === 0) return text.slice(start, index + 1);
  }
  throw new Error(`unterminated ${name}`);
}

const message = { dataset: {}, hidden: true, textContent: '' };
const captured = [];
const stored = [];
const context = vm.createContext({
  Array,
  JSON,
  String,
  URL,
  URLSearchParams,
  document: { getElementById: () => message },
  localStorage: { setItem: (...args) => stored.push(args) },
  window: {
    location: { search: '?ref=old_campaign&lab_id=lab-debugging-skill' },
    aiFeedPostHog: {
      capture: (...args) => captured.push(args),
      getAnonUserId: () => 'anon_0b3c9a3e-5d1f-4c1e-9a55-2f1f0c7d9e11',
    },
  },
});
vm.runInContext("const EMAIL_SUBSCRIBED_KEY = 'ai_feed_email_subscribed_v1';", context);
vm.runInContext("const NUDGE_DONE_KEY = 'ai_feed_subscribe_nudge_done_v1';", context);
vm.runInContext("function t(key) { return key; }", context);
vm.runInContext("function weeklyDayFor() { return 'Saturday'; }", context);
vm.runInContext(extractFunction('sanitizedSubscribePath'), context);
vm.runInContext(extractFunction('captureSubscribeSuccess'), context);
vm.runInContext(extractFunction('captureSubscribeUpdate'), context);
vm.runInContext(extractFunction('shouldRecordSubscribeSuccess'), context);
vm.runInContext(extractFunction('currentReaderId'), context);
vm.runInContext(extractFunction('markSubscribed'), context);
vm.runInContext(extractFunction('setMessage'), context);
vm.runInContext(extractFunction('submitForm'), context);

function signupForm(honeypot = '') {
  const button = { disabled: false, removed: false, remove() { this.removed = true; } };
  const cadence = [{ disabled: false }];
  cadence.value = 'both';
  const form = {
    elements: {
      cadence,
      email: { value: 'reader@example.com', disabled: false, focus() {} },
      website: { value: honeypot },
    },
    querySelector: () => button,
  };
  return { button, form };
}

test('subscribe sanitizer drops every query value but the email choices', () => {
  assert.equal(
    context.sanitizedSubscribePath(
      'https://www.llm-digest.com/subscribe?ref=skill_lab&lab_id=lab-debugging-skill',
    ),
    '/subscribe',
  );
  assert.equal(
    context.sanitizedSubscribePath(
      'https://www.llm-digest.com/subscribe?email=alice@example.com#address',
    ),
    '/subscribe',
  );
  assert.equal(
    context.sanitizedSubscribePath(
      'https://www.llm-digest.com/subscribe?lab_id=lab-debugging-skill&utm_source=email',
    ),
    '/subscribe',
  );
});

test('subscribe sanitizer keeps a valid email language choice', () => {
  assert.equal(context.sanitizedSubscribePath('https://www.llm-digest.com/subscribe?lang=ko'), '/subscribe?lang=ko');
  assert.equal(context.sanitizedSubscribePath('https://www.llm-digest.com/subscribe?lang=xx'), '/subscribe');
  assert.equal(
    context.sanitizedSubscribePath('https://www.llm-digest.com/subscribe?ref=skill_lab&lang=en'),
    '/subscribe?lang=en',
  );
});

test('subscribe sanitizer keeps the weekly cadence choice and nothing else for it', () => {
  const path = (query) => context.sanitizedSubscribePath(`https://www.llm-digest.com/ko/subscribe${query}`);
  assert.equal(path('?cadence=weekly'), '/ko/subscribe?cadence=weekly');
  assert.equal(path('?cadence=weekly&ref=x&time=us'), '/ko/subscribe?time=us&cadence=weekly');
  assert.equal(path('?cadence=both'), '/ko/subscribe');
  assert.equal(path('?cadence=alice@example.com'), '/ko/subscribe');
});

for (const file of ['subscribe.html', 'ko/subscribe.html', 'ru/subscribe.html', 'zh-tw/subscribe.html']) {
  test(`${file} preselects the weekly cadence only when the address asks for it`, () => {
    const page = fs.readFileSync(new URL(`../web/${file}`, import.meta.url), 'utf8');
    const checkedCadence = (search) => {
      const pageContext = vm.createContext({ URLSearchParams, window: { location: { search } } });
      const declarations = page.match(/const PREFERRED_CADENCE = [\s\S]*?\}\)\(\);/)[0];
      const form = extractFunction('formHtml', page);
      vm.runInContext(`${declarations}
        const SEND_SCHEDULE = { weeklyDay: 'Friday' }, SEND_SLOTS = [], PREFERRED_LOCALE = 'en', PREFERRED_SLOT = 'kst';
        const t = (key) => key, escapeHtml = (value) => value;
        ${form}`, pageContext);
      const html = vm.runInContext('formHtml()', pageContext);
      return [...html.matchAll(/name="cadence" value="(\w+)"[^>]*\schecked/g)].map((match) => match[1]);
    };
    assert.deepEqual(checkedCadence('?cadence=weekly'), ['weekly']);
    assert.deepEqual(checkedCadence(''), ['both']);
    assert.deepEqual(checkedCadence('?cadence=daily'), ['both']);
  });
}

test('honeypot responses never count as successful subscriptions', () => {
  assert.equal(context.shouldRecordSubscribeSuccess(''), true);
  assert.equal(context.shouldRecordSubscribeSuccess('   '), true);
  assert.equal(context.shouldRecordSubscribeSuccess('bot.example'), false);
});

test('successful submit records the edition choice but never the email or query values', async () => {
  captured.length = 0;
  stored.length = 0;
  context.fetch = async () => ({ ok: true, status: 200 });
  const { form } = signupForm();

  await context.submitForm(form);

  assert.equal(captured.length, 1);
  assert.equal(captured[0][0], 'subscribe_success');
  assert.deepEqual(
    JSON.parse(JSON.stringify(captured[0][1])),
    { locale: 'en', send_time: 'kst', cadence: 'both' },
  );
  assert.equal(JSON.stringify(captured).includes('reader@example.com'), false);
  assert.equal(stored.length, 2);
});

test('honeypot 200 keeps neutral success UI without recording a conversion', async () => {
  captured.length = 0;
  stored.length = 0;
  let submittedBody = null;
  context.fetch = async (_url, options) => {
    submittedBody = JSON.parse(options.body);
    return { ok: true, status: 200 };
  };
  const { button, form } = signupForm(' bot.example ');

  await context.submitForm(form);

  assert.equal(submittedBody.hp, 'bot.example');
  assert.equal(submittedBody.reader_id, 'anon_0b3c9a3e-5d1f-4c1e-9a55-2f1f0c7d9e11');
  assert.equal(captured.length, 0);
  assert.equal(stored.length, 0);
  assert.equal(button.removed, true);
  assert.equal(message.dataset.state, 'ok');
});

test('subscribe sanitizer executes before PostHog can capture a page view', () => {
  assert.ok(
    source.indexOf('function sanitizedSubscribePath(rawHref)') <
      source.indexOf('src="/posthog-client.js'),
  );
});

test('a returning subscriber is told their subscription is updated and is recorded as an update', async () => {
  captured.length = 0;
  context.fetch = async () => ({ ok: true, status: 200, json: async () => ({ ok: true, existing: true }) });
  const { form } = signupForm();

  await context.submitForm(form);

  assert.equal(captured.length, 1);
  assert.equal(captured[0][0], 'subscribe_update');
  assert.equal(message.textContent, 'subscribe.msgUpdated');
  assert.equal(message.dataset.state, 'ok');
});
