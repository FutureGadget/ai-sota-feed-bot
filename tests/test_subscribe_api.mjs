import assert from 'node:assert/strict';
import test from 'node:test';

import { POST } from '../api/subscribe.js';

async function invoke(body, fetchImpl) {
  const previousKey = process.env.EMAIL_API_KEY;
  const previousFetch = global.fetch;
  process.env.EMAIL_API_KEY = 'test-key';
  global.fetch = fetchImpl;
  try {
    const response = await POST(new Request('https://example.com/api/subscribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }));
    return { statusCode: response.status, body: await response.json() };
  } finally {
    global.fetch = previousFetch;
    if (previousKey === undefined) delete process.env.EMAIL_API_KEY;
    else process.env.EMAIL_API_KEY = previousKey;
  }
}

test('rejects invalid email before calling the provider', async () => {
  let called = false;
  const res = await invoke({ email: 'not-an-email' }, async () => {
    called = true;
    return new Response();
  });
  assert.equal(res.statusCode, 400);
  assert.equal(res.body.error, 'invalid_email');
  assert.equal(called, false);
});

test('accepts a successful provider response', async () => {
  const res = await invoke({ email: 'reader@example.com' }, async () =>
    new Response('{}', { status: 201 }),
  );
  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { ok: true });
});

test('treats duplicate contacts as idempotent success', async () => {
  for (const status of [409, 422]) {
    const res = await invoke({ email: 'reader@example.com' }, async () =>
      new Response('{}', { status }),
    );
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.body, { ok: true });
  }
});

test('reports provider failure without exposing credentials', async () => {
  const res = await invoke({ email: 'reader@example.com' }, async () =>
    new Response('provider rejected request', { status: 403 }),
  );
  assert.equal(res.statusCode, 502);
  assert.equal(res.body.error, 'provider_error');
  assert.equal(res.body.status, 403);
});

test('reports provider network failure', async () => {
  const res = await invoke({ email: 'reader@example.com' }, async () => {
    throw new Error('offline');
  });
  assert.equal(res.statusCode, 502);
  assert.equal(res.body.error, 'provider_unreachable');
});

// The subscriber lookup (GET /contacts/<email>) runs before the create when a
// digest segment is configured. Tests about the create path answer it "not
// found" so their queued responses keep their order.
function lookupMiss(impl) {
  return async (url, init) => {
    if ((init?.method || 'GET') === 'GET' && /\/contacts\/[^/]+$/.test(String(url))) {
      return new Response('{"message":"not found"}', { status: 404 });
    }
    return impl(url, init);
  };
}

async function invokeCapturing(body, responses) {
  const calls = [];
  const res = await invoke(body, async (_url, options) => {
    calls.push(JSON.parse(options.body));
    return responses.shift();
  });
  return { res, calls };
}

test('stores the signup browser anonymous id as the contact reader_id', async () => {
  const readerId = 'anon_0b3c9a3e-5d1f-4c1e-9a55-2f1f0c7d9e11';
  const { res, calls } = await invokeCapturing(
    { email: 'reader@example.com', reader_id: readerId },
    [new Response('{}', { status: 201 })],
  );
  assert.equal(res.statusCode, 200);
  assert.equal(calls.length, 1);
  assert.deepEqual(calls[0].properties, { reader_id: readerId });
});

test('mints a fresh reader_id when the supplied one is malformed', async () => {
  const { calls } = await invokeCapturing(
    { email: 'reader@example.com', reader_id: 'alice@example.com' },
    [new Response('{}', { status: 201 })],
  );
  assert.match(calls[0].properties.reader_id, /^anon_[0-9a-f-]{36}$/);
  assert.notEqual(calls[0].properties.reader_id, 'alice@example.com');
});

test('retries without properties when the provider rejects them', async () => {
  const { res, calls } = await invokeCapturing(
    { email: 'reader@example.com' },
    [new Response('{"message":"unknown property"}', { status: 422 }), new Response('{}', { status: 201 })],
  );
  assert.equal(res.statusCode, 200);
  assert.equal(calls.length, 2);
  assert.ok(calls[0].properties);
  assert.equal(calls[1].properties, undefined);
  assert.equal(calls[1].email, 'reader@example.com');
});

async function withEnv(env, fn) {
  const saved = Object.fromEntries(Object.keys(env).map((k) => [k, process.env[k]]));
  for (const [k, v] of Object.entries(env)) {
    if (v === undefined) delete process.env[k];
    else process.env[k] = v;
  }
  try {
    await fn();
  } finally {
    for (const [k, v] of Object.entries(saved)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  }
}

const KO_TOPICS = {
  EMAIL_SEGMENT_ID: 'seg-en', EMAIL_TOPIC_ID_DAILY: 't-daily', EMAIL_TOPIC_ID_WEEKLY: 't-weekly',
  EMAIL_TOPIC_ID_DAILY_KO: 't-daily-ko', EMAIL_TOPIC_ID_WEEKLY_KO: 't-weekly-ko',
};

function recordingFetch(responses) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url: String(url), method: init?.method || 'GET' });
    return responses.shift() || new Response('{}', { status: 200 });
  };
  return { calls, impl };
}

test('a Korean signup joins the one segment on the Korean topics', async () => {
  await withEnv(KO_TOPICS, async () => {
    const ko = await invokeCapturing({ email: 'reader@example.com', locale: 'ko' }, [new Response('{}', { status: 201 })]);
    assert.deepEqual(ko.calls[0].segments, [{ id: 'seg-en' }]);
    assert.deepEqual(ko.calls[0].topics, [
      { id: 't-daily', subscription: 'opt_out' }, { id: 't-weekly', subscription: 'opt_out' },
      { id: 't-daily-ko', subscription: 'opt_in' }, { id: 't-weekly-ko', subscription: 'opt_in' },
    ]);
  });
  // Without Korean topics a Korean signup gets the English send.
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en', EMAIL_TOPIC_ID_DAILY_KO: undefined, EMAIL_TOPIC_ID_WEEKLY_KO: undefined }, async () => {
    const fallback = await invokeCapturing({ email: 'reader@example.com', locale: 'ko' }, [new Response('{}', { status: 201 })]);
    assert.deepEqual(fallback.calls[0].segments, [{ id: 'seg-en' }]);
  });
});

test('a leftover per-language segment secret is ignored, and a returning reader is never moved out of the digest segment', async () => {
  await withEnv({ ...KO_TOPICS, EMAIL_SEGMENT_ID_KO: 'seg-ko', EMAIL_SEGMENT_ID_EN_US: undefined }, async () => {
    const created = await invokeCapturing({ email: 'reader@example.com', locale: 'ko' }, [new Response('{}', { status: 201 })]);
    assert.deepEqual(created.calls[0].segments, [{ id: 'seg-en' }]);
    const { calls, impl } = recordingFetch([new Response('{}', { status: 409 })]);
    const res = await invoke({ email: 'reader@example.com', locale: 'en' }, impl);
    assert.equal(res.statusCode, 200);
    assert.ok(calls.every((c) => c.method !== 'DELETE'), 'no segment leave');
    assert.ok(calls.every((c) => !c.url.includes('seg-ko')), 'the leftover segment is never used');
  });
});

test('a contact that exists without the digest (a storyline follower) joins the digest segment on signup', async () => {
  // A follow creates the contact in the followers segment only, so the
  // signup's create answers 409.
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en' }, async () => {
    const { calls, impl } = recordingFetch([new Response('{}', { status: 409 }), new Response('{}', { status: 201 })]);
    const res = await invoke({ email: 'follower@example.com' }, lookupMiss(impl));
    assert.equal(res.statusCode, 200);
    const joined = calls.filter((c) => c.method === 'POST' && c.url.endsWith('/contacts/follower%40example.com/segments/seg-en'));
    assert.equal(joined.length, 1, 'the signup joins the digest segment');
  });
});

test('a signup is refused when an existing contact cannot join the digest segment', async () => {
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en' }, async () => {
    const { impl } = recordingFetch([new Response('{}', { status: 409 }), new Response('{}', { status: 500 })]);
    const res = await invoke({ email: 'follower@example.com' }, impl);
    assert.equal(res.statusCode, 502, 'the reader is not told it worked');
  });
});

test('a new subscriber is not moved between editions', async () => {
  await withEnv(KO_TOPICS, async () => {
    const { calls, impl } = recordingFetch([new Response('{}', { status: 201 })]);
    const res = await invoke({ email: 'reader@example.com', locale: 'ko' }, impl);
    assert.equal(res.statusCode, 200);
    assert.ok(calls.every((c) => !c.url.includes('/segments/')));
  });
});

async function withFrom(fn) {
  const saved = process.env.EMAIL_FROM;
  process.env.EMAIL_FROM = 'LLM Digest <digest@example.com>';
  try {
    await fn();
  } finally {
    if (saved === undefined) delete process.env.EMAIL_FROM;
    else process.env.EMAIL_FROM = saved;
  }
}

function capturingFetch(responses) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url: String(url), method: init?.method || 'GET', body: init?.body ? JSON.parse(init.body) : null });
    return responses.shift() || new Response('{}', { status: 200 });
  };
  return { calls, impl };
}

test('a new subscriber gets one welcome email in their language', async () => {
  await withFrom(async () => {
    const { calls, impl } = capturingFetch([new Response('{}', { status: 201 }), new Response('{}', { status: 200 })]);
    const res = await invoke({ email: 'reader@example.com', locale: 'ko' }, impl);
    assert.equal(res.statusCode, 200);
    assert.equal(calls.length, 2);
    assert.equal(calls[1].url, 'https://api.resend.com/emails');
    assert.deepEqual(calls[1].body.to, ['reader@example.com']);
    assert.equal(calls[1].body.from, 'LLM Digest <digest@example.com>');
    assert.match(calls[1].body.subject, /구독을 환영합니다/);
    assert.match(calls[1].body.html, /\/ko\/daily\?utm_source=email/);
    assert.match(calls[1].body.html, /데일리 브리프/);
    assert.match(calls[1].body.html, /<meta name="color-scheme" content="light dark">/);
    assert.doesNotMatch(calls[1].body.html, /연락처|답장/);
    assert.equal(calls[1].body.reply_to, undefined);
  });
});

test('a weekly-only welcome describes and links only the weekly recap', async () => {
  await withFrom(async () => {
    const { calls, impl } = capturingFetch([new Response('{}', { status: 201 }), new Response('{}', { status: 200 })]);
    await invoke({ email: 'reader@example.com', weekly_only: true }, impl);
    assert.match(calls[1].body.subject, /welcome to LLM Digest/);
    assert.match(calls[1].body.text, /Weekly recap: Saturday at 8:00 Seoul time/);
    assert.doesNotMatch(calls[1].body.text, /Daily brief/);
    assert.match(calls[1].body.html, /\/weekly\?utm_source=email/);
    assert.match(calls[1].body.html, /Read this week(?:'|&#39;)s recap/);
    assert.doesNotMatch(calls[1].body.html, /contacts|[Rr]eply/);
    assert.equal(calls[1].body.reply_to, undefined);
  });
});

test('an existing subscriber gets no welcome email', async () => {
  await withFrom(async () => {
    const { calls, impl } = capturingFetch([new Response('{}', { status: 409 })]);
    const res = await invoke({ email: 'reader@example.com' }, impl);
    assert.equal(res.statusCode, 200);
    assert.equal(calls.filter((c) => c.url.endsWith('/emails')).length, 0);
  });
});

test('a failed welcome email never fails the signup', async () => {
  await withFrom(async () => {
    const { impl } = capturingFetch([new Response('{}', { status: 201 }), new Response('boom', { status: 500 })]);
    const res = await invoke({ email: 'reader@example.com' }, impl);
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.body, { ok: true });
  });
});


async function withUsSegment(fn) {
  const keys = ['EMAIL_SEGMENT_ID', 'EMAIL_SEGMENT_ID_EN_US', 'EMAIL_FROM'];
  const saved = Object.fromEntries(keys.map((k) => [k, process.env[k]]));
  Object.assign(process.env, {
    EMAIL_SEGMENT_ID: 'seg-en', EMAIL_SEGMENT_ID_EN_US: 'seg-us',
    EMAIL_FROM: 'LLM Digest <digest@example.com>',
  });
  try {
    await fn();
  } finally {
    for (const k of keys) {
      if (saved[k] === undefined) delete process.env[k];
      else process.env[k] = saved[k];
    }
  }
}

test('an English signup can pick the US-morning send', async () => {
  await withUsSegment(async () => {
    const { calls, impl } = capturingFetch([new Response('{}', { status: 201 }), new Response('{}', { status: 200 })]);
    await invoke({ email: 'reader@example.com', send_time: 'us' }, lookupMiss(impl));
    assert.deepEqual(calls[0].body.segments, [{ id: 'seg-us' }]);
    assert.match(calls[1].body.text, /11:30 UTC, early morning in New York/);
    const def = capturingFetch([new Response('{}', { status: 201 }), new Response('{}', { status: 200 })]);
    await invoke({ email: 'reader@example.com' }, lookupMiss(def.impl));
    assert.deepEqual(def.calls[0].body.segments, [{ id: 'seg-en' }]);
    assert.match(def.calls[1].body.text, /8:00 Seoul time \(23:00 UTC\)/);
    const ko = capturingFetch([new Response('{}', { status: 201 }), new Response('{}', { status: 200 })]);
    await invoke({ email: 'reader@example.com', locale: 'ko', send_time: 'us' }, lookupMiss(ko.impl));
    assert.deepEqual(ko.calls[0].body.segments, [{ id: 'seg-en' }], 'the US-morning send is English only');
  });
});

test('the US-morning choice falls back to the original send until its segment exists', async () => {
  const saved = process.env.EMAIL_SEGMENT_ID_EN_US;
  delete process.env.EMAIL_SEGMENT_ID_EN_US;
  const prev = process.env.EMAIL_SEGMENT_ID;
  process.env.EMAIL_SEGMENT_ID = 'seg-en';
  try {
    const { calls, impl } = capturingFetch([new Response('{}', { status: 201 })]);
    await invoke({ email: 'reader@example.com', send_time: 'us' }, lookupMiss(impl));
    assert.deepEqual(calls[0].body.segments, [{ id: 'seg-en' }]);
  } finally {
    if (saved !== undefined) process.env.EMAIL_SEGMENT_ID_EN_US = saved;
    if (prev === undefined) delete process.env.EMAIL_SEGMENT_ID;
    else process.env.EMAIL_SEGMENT_ID = prev;
  }
});

test('an existing reader who switches send time leaves every other edition', async () => {
  await withUsSegment(async () => {
    const { calls, impl } = capturingFetch([
      new Response('{}', { status: 409 }),
      new Response('{}', { status: 200 }),
    ]);
    const res = await invoke({ email: 'reader@example.com', send_time: 'us' }, lookupMiss(impl));
    assert.equal(res.statusCode, 200);
    assert.deepEqual(calls.slice(1).map((c) => [c.method, c.url.split('/segments/')[1]]), [
      ['POST', 'seg-us'],
      ['DELETE', 'seg-en'],
    ]);
  });
});

test('client config lists the US-morning send only when its segment exists', async () => {
  const { GET } = await import('../api/client-config.js');
  const saved = process.env.EMAIL_SEGMENT_ID_EN_US;
  try {
    delete process.env.EMAIL_SEGMENT_ID_EN_US;
    let body = await (await GET(new Request('https://example.com/api/client-config'))).json();
    assert.deepEqual(body.digest.email_send_slots, ['kst']);
    process.env.EMAIL_SEGMENT_ID_EN_US = 'seg-us';
    body = await (await GET(new Request('https://example.com/api/client-config'))).json();
    assert.deepEqual(body.digest.email_send_slots, ['kst', 'us']);
  } finally {
    if (saved === undefined) delete process.env.EMAIL_SEGMENT_ID_EN_US;
    else process.env.EMAIL_SEGMENT_ID_EN_US = saved;
  }
});

test('a routed signup creates the contact in the default segment with explicit topics, and a returning reader gets a bare topic array', async () => {
  const env = {
    EMAIL_SEGMENT_ID: 'seg-general', EMAIL_TOPIC_ID_DAILY: 't-daily', EMAIL_TOPIC_ID_WEEKLY: 't-weekly',
    EMAIL_TOPIC_ID_DAILY_RU: 't-daily-ru', EMAIL_TOPIC_ID_WEEKLY_RU: 't-weekly-ru',
  };
  const saved = Object.fromEntries(Object.keys(env).map((k) => [k, process.env[k]]));
  Object.assign(process.env, env);
  try {
    const calls = [];
    const record = (status) => async (url, init = {}) => {
      calls.push({ url: String(url), method: init.method, body: init.body ? JSON.parse(init.body) : undefined });
      return new Response('{}', { status: calls.length === 1 ? status : 200 });
    };
    await invoke({ email: 'ru@example.com', locale: 'ru' }, lookupMiss(record(201)));
    const created = calls[0].body;
    assert.deepEqual(created.segments, [{ id: 'seg-general' }]);
    assert.deepEqual(created.topics, [
      { id: 't-daily', subscription: 'opt_out' }, { id: 't-weekly', subscription: 'opt_out' },
      { id: 't-daily-ru', subscription: 'opt_in' }, { id: 't-weekly-ru', subscription: 'opt_in' },
    ]);
    assert.equal(created.properties.edition, 'ru');

    calls.length = 0;
    const res = await invoke({ email: 'ru@example.com', locale: 'ru' }, lookupMiss(record(409)));
    assert.equal(res.statusCode, 200);
    const patch = calls.find((c) => c.method === 'PATCH' && c.url.endsWith('/topics'));
    assert.ok(Array.isArray(patch.body), 'Resend takes a bare array of topic choices');
    assert.deepEqual(patch.body, created.topics);
  } finally {
    for (const [k, v] of Object.entries(saved)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  }
});

// Resend's create upserts: a returning subscriber's create answers 201 with
// their existing id, so the handler looks the contact up first.
function lookupFetch({ contact, segments, contactStatus = 200, segmentsStatus = 200 }) {
  const calls = [];
  const impl = async (url, init) => {
    const method = init?.method || 'GET';
    const u = String(url);
    calls.push({ url: u, method, body: init?.body ? JSON.parse(init.body) : null });
    if (method === 'GET' && u.endsWith('/segments')) {
      return new Response(JSON.stringify({ object: 'list', data: segments || [] }), { status: segmentsStatus });
    }
    if (method === 'GET') return new Response(JSON.stringify(contact || {}), { status: contactStatus });
    if (u.endsWith('/contacts')) return new Response('{"id":"c-1","object":"contact"}', { status: 201 });
    return new Response('{}', { status: 200 });
  };
  return { calls, impl };
}

const welcomes = (calls) => calls.filter((c) => c.method === 'POST' && c.url.endsWith('/emails'));

test('a subscriber who signs up again gets no second welcome and is reported as existing', async () => {
  await withEnv({ ...KO_TOPICS, EMAIL_FROM: 'LLM Digest <digest@example.com>' }, async () => {
    const { calls, impl } = lookupFetch({
      contact: { id: 'c-1', email: 'reader@example.com', unsubscribed: false },
      segments: [{ id: 'seg-en' }],
    });
    const res = await invoke({ email: 'reader@example.com', locale: 'ko', weekly_only: true }, impl);
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.body, { ok: true, existing: true });
    assert.equal(welcomes(calls).length, 0);
    const create = calls.find((c) => c.method === 'POST' && c.url.endsWith('/contacts'));
    assert.ok(create, 'the upsert still writes the new edition and cadence');
    assert.deepEqual(create.body.topics.find((t) => t.id === 't-daily-ko'), { id: 't-daily-ko', subscription: 'opt_out' });
  });
});

test('a storyline follower who subscribes is a new digest reader and gets the welcome', async () => {
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en', EMAIL_FROM: 'LLM Digest <digest@example.com>' }, async () => {
    const { calls, impl } = lookupFetch({
      contact: { id: 'c-1', email: 'follower@example.com', unsubscribed: false },
      segments: [{ id: 'seg-followers' }],
    });
    const res = await invoke({ email: 'follower@example.com' }, impl);
    assert.deepEqual(res.body, { ok: true });
    assert.equal(welcomes(calls).length, 1);
  });
});

test('a reader who had unsubscribed and signs up again gets the welcome', async () => {
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en', EMAIL_FROM: 'LLM Digest <digest@example.com>' }, async () => {
    const { calls, impl } = lookupFetch({
      contact: { id: 'c-1', email: 'reader@example.com', unsubscribed: true },
      segments: [{ id: 'seg-en' }],
    });
    const res = await invoke({ email: 'reader@example.com' }, impl);
    assert.deepEqual(res.body, { ok: true });
    assert.equal(welcomes(calls).length, 1);
  });
});

test('a failed subscriber lookup never fails the signup', async () => {
  await withEnv({ EMAIL_SEGMENT_ID: 'seg-en', EMAIL_FROM: 'LLM Digest <digest@example.com>' }, async () => {
    const { calls, impl } = lookupFetch({ contactStatus: 500 });
    const res = await invoke({ email: 'reader@example.com' }, impl);
    assert.equal(res.statusCode, 200);
    assert.deepEqual(res.body, { ok: true });
    assert.equal(welcomes(calls).length, 1);
  });
});
