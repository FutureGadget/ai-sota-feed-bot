import assert from 'node:assert/strict';
import { createECDH, createHash } from 'node:crypto';
import fs from 'node:fs';
import test from 'node:test';

import { GET as clientConfigGET } from '../api/client-config.js';
import { MAX_BODY_BYTES, POST, parseCommand, parseTimeZone } from '../api/push.js';

const ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc123:APA91b-token';
const P256DH = createECDH('prime256v1').generateKeys().toString('base64url');
const OFF_CURVE = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 7)]).toString('base64url');
const AUTH = Buffer.alloc(16, 9).toString('base64url');
const KEY = `push/subs/${createHash('sha256').update(ENDPOINT).digest('hex')}.json`;

function fakeBucket() {
  const objects = new Map();
  return {
    objects,
    async get(key) {
      return objects.has(key) ? { json: async () => JSON.parse(objects.get(key)) } : null;
    },
    async put(key, value) {
      objects.set(key, String(value));
    },
    async delete(key) {
      objects.delete(key);
    },
  };
}

function post(body, headers = {}) {
  const text = typeof body === 'string' ? body : JSON.stringify(body);
  return new Request('https://www.llm-digest.com/api/push', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: text,
  });
}

const subscribe = (extra = {}) => ({
  action: 'subscribe',
  subscription: { endpoint: ENDPOINT, keys: { p256dh: P256DH, auth: AUTH } },
  locale: 'ko',
  time_zone: 'Asia/Seoul',
  prefs: { front: true, watch: false },
  watch: ['claude-code', 'Bad Slug', 'claude-code'],
  follows: ['deepseek-flash'],
  ...extra,
});

async function withKey(value, fn) {
  const previous = process.env.VAPID_PUBLIC_KEY;
  if (value === undefined) delete process.env.VAPID_PUBLIC_KEY;
  else process.env.VAPID_PUBLIC_KEY = value;
  try {
    return await fn();
  } finally {
    if (previous === undefined) delete process.env.VAPID_PUBLIC_KEY;
    else process.env.VAPID_PUBLIC_KEY = previous;
  }
}

test('subscribe writes one record per endpoint with parsed fields', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    const res = await POST(post(subscribe()), { bucket, now: () => new Date('2026-12-04T01:00:00Z') });
    assert.equal(res.status, 200);
    assert.deepEqual([...bucket.objects.keys()], [KEY]);
    const record = JSON.parse(bucket.objects.get(KEY));
    assert.deepEqual(record, {
      v: 1,
      endpoint: ENDPOINT,
      keys: { p256dh: P256DH, auth: AUTH },
      locale: 'ko',
      time_zone: 'Asia/Seoul',
      prefs: { paused: false, front: true, watch: false, storylines: true, recaps: true },
      watch: ['claude-code'],
      follows: ['deepseek-flash'],
      created_at: '2026-12-04T01:00:00.000Z',
      updated_at: '2026-12-04T01:00:00.000Z',
    });
  });
});

test('a second subscribe updates the record and keeps created_at', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    await POST(post(subscribe()), { bucket, now: () => new Date('2026-12-04T01:00:00Z') });
    await POST(post(subscribe({ prefs: { paused: true }, watch: [] })), { bucket, now: () => new Date('2026-12-05T01:00:00Z') });
    assert.equal(bucket.objects.size, 1);
    const record = JSON.parse(bucket.objects.get(KEY));
    assert.equal(record.created_at, '2026-12-04T01:00:00.000Z');
    assert.equal(record.updated_at, '2026-12-05T01:00:00.000Z');
    assert.equal(record.prefs.paused, true);
    assert.deepEqual(record.watch, []);
  });
});

test('unsubscribe deletes the record', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    await POST(post(subscribe()), { bucket });
    const res = await POST(post({ action: 'unsubscribe', endpoint: ENDPOINT }), { bucket });
    assert.equal(res.status, 200);
    assert.equal(bucket.objects.size, 0);
  });
});

test('every rejected write leaves the bucket untouched', async () => {
  await withKey('BPublicKey', async () => {
    const cases = [
      [subscribe({ subscription: { endpoint: 'http://fcm.googleapis.com/fcm/send/x', keys: { p256dh: P256DH, auth: AUTH } } }), 400],
      [subscribe({ subscription: { endpoint: 'https://evil.example.com/push', keys: { p256dh: P256DH, auth: AUTH } } }), 400],
      [subscribe({ subscription: { endpoint: 'https://fcm.googleapis.com.evil.com/x', keys: { p256dh: P256DH, auth: AUTH } } }), 400],
      [subscribe({ subscription: { endpoint: ENDPOINT, keys: { p256dh: AUTH, auth: AUTH } } }), 400],
      [subscribe({ subscription: { endpoint: ENDPOINT, keys: { p256dh: P256DH, auth: P256DH } } }), 400],
      [{ action: 'drop_table' }, 400],
      ['not json', 400],
      [subscribe({ follows: ['x'.repeat(MAX_BODY_BYTES)] }), 413],
    ];
    for (const [body, status] of cases) {
      const bucket = fakeBucket();
      const res = await POST(post(body), { bucket });
      assert.equal(res.status, status, JSON.stringify(body).slice(0, 120));
      assert.equal(bucket.objects.size, 0);
    }
  });
});

test('a key of the right length but off the P-256 curve is refused', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    const body = subscribe({ subscription: { endpoint: ENDPOINT, keys: { p256dh: OFF_CURVE, auth: AUTH } } });
    const res = await POST(post(body), { bucket });
    assert.equal(res.status, 400);
    assert.equal(bucket.objects.size, 0);
  });
});

test('a chunked body with no length is cut off at the limit', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    let pulled = 0;
    const stream = new ReadableStream({
      pull(controller) {
        pulled += 1;
        controller.enqueue(new TextEncoder().encode(' '.repeat(4096)));
        if (pulled > 1000) controller.close();
      },
    });
    const request = new Request('https://www.llm-digest.com/api/push', { method: 'POST', body: stream, duplex: 'half' });
    const res = await POST(request, { bucket });
    assert.equal(res.status, 413);
    assert.ok(pulled < 10, `read ${pulled} chunks before stopping`);
  });
});

test('Safari, Firefox and Edge push services are accepted', () => {
  for (const endpoint of [
    'https://web.push.apple.com/QGuQyavXutnMH6E',
    'https://updates.push.services.mozilla.com/wpush/v2/gAAAA',
    'https://wns2-par02p.notify.windows.com/w/?token=BQYAAAB',
  ]) {
    const command = parseCommand(subscribe({ subscription: { endpoint, keys: { p256dh: P256DH, auth: AUTH } } }));
    assert.equal(command.action, 'subscribe', endpoint);
  }
});

test('cross-origin writes, rate-limited callers and a disabled feature are refused', async () => {
  await withKey('BPublicKey', async () => {
    const bucket = fakeBucket();
    let res = await POST(post(subscribe(), { Origin: 'https://evil.example.com' }), { bucket });
    assert.equal(res.status, 403);
    res = await POST(post(subscribe()), { bucket, limiter: { limit: async () => ({ success: false }) } });
    assert.equal(res.status, 429);
    assert.equal(bucket.objects.size, 0);
  });
  await withKey(undefined, async () => {
    const bucket = fakeBucket();
    const res = await POST(post(subscribe()), { bucket });
    assert.equal(res.status, 503);
    assert.equal(bucket.objects.size, 0);
  });
});

test('an unknown time zone falls back to UTC', () => {
  assert.equal(parseTimeZone('America/New_York'), 'America/New_York');
  assert.equal(parseTimeZone('Mars/Olympus'), 'UTC');
  assert.equal(parseTimeZone('../../etc'), 'UTC');
});

test('client config exposes the public key only when it is set', async () => {
  await withKey(undefined, async () => {
    const config = await (await clientConfigGET()).json();
    assert.equal(config.push.vapid_public_key, null);
  });
  await withKey('BPublicKey', async () => {
    const config = await (await clientConfigGET()).json();
    assert.equal(config.push.vapid_public_key, 'BPublicKey');
  });
});

test('no API route can read push/ keys and the R2 sync never touches them', () => {
  const source = fs.readFileSync(new URL('../worker/src/r2-source.js', import.meta.url), 'utf8');
  assert.match(source, /bucket\.get\(`data\/\$\{key\}`\)/);
  const sync = fs.readFileSync(new URL('../scripts/r2_sync.py', import.meta.url), 'utf8');
  for (const match of sync.matchAll(/s3:\/\/\{bucket\}\/([^"]*)/g)) {
    assert.ok(match[1].startsWith('data/') || match[1].startsWith('{MANIFEST_KEY}'), match[1]);
  }
  assert.match(sync, /MANIFEST_KEY = "_deploy\//);
});
