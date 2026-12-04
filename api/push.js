// POST /api/push - a reader's Web Push subscription and what it wants pushed.
//
// { action: "subscribe", subscription: { endpoint, keys: { p256dh, auth } },
//   locale, time_zone, prefs: { paused, front, watch, storylines, recaps },
//   watch: [slug], follows: [slug] }       -> upsert the whole record
// { action: "unsubscribe", endpoint }      -> delete it
//
// One private R2 object per subscription, push/subs/<sha256(endpoint)>.json,
// read only by pipeline/push_notify.py. The API's R2 data source reads only
// keys under data/ (worker/src/r2-source.js), and scripts/r2_sync.py writes
// and removes only data/ keys, so no route can serve or overwrite these.
//
// This is a public write, so every field is parsed here into a fixed shape:
// a bounded body, an https endpoint on a known push service, keys of the
// exact length the Push API produces, known slugs, a real time zone.
// Knowing the endpoint is what lets a caller change or delete a record; the
// browser never shows it to anyone. Disabled (503) until VAPID_PUBLIC_KEY is set.

import { DEFAULT_LOCALE, parseLocale } from '../lib/locales.js';

export const SUBS_PREFIX = 'push/subs/';
export const TRIGGERS = ['front', 'watch', 'storylines', 'recaps'];
export const MAX_BODY_BYTES = 8192;
export const MAX_SLUGS = 50;
const MAX_ENDPOINT_CHARS = 1024;
const SLUG_RE = /^[a-z0-9][a-z0-9-]{0,99}$/;
const TIME_ZONE_RE = /^[A-Za-z][A-Za-z0-9_+\-/]{0,63}$/;
const B64URL_RE = /^[A-Za-z0-9_-]+=*$/;
// The push services browsers subscribe through: Chromium (FCM), Safari (Apple),
// Firefox (Mozilla) and Edge on Windows (WNS).
const PUSH_HOSTS = [
  /^fcm\.googleapis\.com$/,
  /^(?:[a-z0-9-]+\.)*push\.apple\.com$/,
  /^(?:[a-z0-9-]+\.)*push\.services\.mozilla\.com$/,
  /^(?:[a-z0-9-]+\.)*notify\.windows\.com$/,
];

const json = (body, status = 200) =>
  Response.json(body, { status, headers: { 'Cache-Control': 'no-store' } });

function b64urlBytes(value) {
  const text = String(value || '');
  if (!text || text.length > 200 || !B64URL_RE.test(text)) return null;
  try {
    const padded = text.replace(/=+$/, '').replace(/-/g, '+').replace(/_/g, '/');
    const binary = atob(padded + '='.repeat((4 - (padded.length % 4)) % 4));
    return Uint8Array.from(binary, (c) => c.charCodeAt(0));
  } catch {
    return null;
  }
}

export function parseEndpoint(value) {
  const text = String(value || '');
  if (!text || text.length > MAX_ENDPOINT_CHARS) return null;
  let url;
  try {
    url = new URL(text);
  } catch {
    return null;
  }
  if (url.protocol !== 'https:' || url.username || url.password || url.port) return null;
  return PUSH_HOSTS.some((re) => re.test(url.hostname)) ? url.toString() : null;
}

// p256dh is an uncompressed P-256 point (65 bytes, 0x04 first); auth is 16 bytes.
export function parseSubscription(raw) {
  const endpoint = parseEndpoint(raw?.endpoint);
  const p256dh = b64urlBytes(raw?.keys?.p256dh);
  const auth = b64urlBytes(raw?.keys?.auth);
  if (!endpoint || !p256dh || p256dh.length !== 65 || p256dh[0] !== 4 || !auth || auth.length !== 16) return null;
  return { endpoint, keys: { p256dh: String(raw.keys.p256dh), auth: String(raw.keys.auth) } };
}

export function parseTimeZone(value) {
  const text = String(value || '');
  if (!TIME_ZONE_RE.test(text)) return 'UTC';
  try {
    return new Intl.DateTimeFormat('en-US', { timeZone: text }).resolvedOptions().timeZone;
  } catch {
    return 'UTC';
  }
}

// Every trigger defaults on; only an explicit false turns one off.
export function parsePrefs(raw) {
  const prefs = { paused: raw?.paused === true };
  for (const trigger of TRIGGERS) prefs[trigger] = raw?.[trigger] !== false;
  return prefs;
}

export function parseSlugs(raw) {
  const out = [];
  for (const slug of Array.isArray(raw) ? raw : []) {
    if (typeof slug === 'string' && SLUG_RE.test(slug) && !out.includes(slug)) out.push(slug);
  }
  return out.slice(-MAX_SLUGS);
}

// The request body, as a command: { action: 'subscribe', record } |
// { action: 'unsubscribe', endpoint } | { error }.
export function parseCommand(body) {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return { error: 'invalid_body' };
  if (body.action === 'unsubscribe') {
    const endpoint = parseEndpoint(body.endpoint);
    return endpoint ? { action: 'unsubscribe', endpoint } : { error: 'invalid_endpoint' };
  }
  if (body.action !== 'subscribe') return { error: 'invalid_action' };
  const subscription = parseSubscription(body.subscription);
  if (!subscription) return { error: 'invalid_subscription' };
  return {
    action: 'subscribe',
    record: {
      v: 1,
      ...subscription,
      locale: parseLocale(body.locale || DEFAULT_LOCALE),
      time_zone: parseTimeZone(body.time_zone),
      prefs: parsePrefs(body.prefs),
      watch: parseSlugs(body.watch),
      follows: parseSlugs(body.follows),
    },
  };
}

export async function subscriptionKey(endpoint) {
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(endpoint));
  const hex = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
  return `${SUBS_PREFIX}${hex}.json`;
}

export function pushEnabled(env = process.env) {
  return Boolean(String(env.VAPID_PUBLIC_KEY || '').trim());
}

function sameOrigin(request) {
  const origin = request.headers.get('Origin');
  if (!origin) return true;
  try {
    return new URL(origin).host === new URL(request.url).host;
  } catch {
    return false;
  }
}

// Reads at most MAX_BODY_BYTES, also for a chunked body with no length.
async function readBody(request) {
  const declared = Number(request.headers.get('Content-Length') || 0);
  if (declared > MAX_BODY_BYTES || !request.body) return { tooLarge: declared > MAX_BODY_BYTES, body: null };
  const reader = request.body.getReader();
  const chunks = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel().catch(() => {});
      return { tooLarge: true };
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  try {
    return { body: JSON.parse(new TextDecoder().decode(bytes)) };
  } catch {
    return { body: null };
  }
}

// A 65-byte key can still be off the curve, and the sender could never
// encrypt for it.
async function onCurve(p256dh) {
  try {
    await crypto.subtle.importKey('raw', b64urlBytes(p256dh), { name: 'ECDH', namedCurve: 'P-256' }, false, []);
    return true;
  } catch {
    return false;
  }
}

// bucket: an R2 bucket (get/put/delete); limiter: an optional Workers rate
// limit binding. Both come from the Worker env, or from fakes in tests and
// the local preview.
export async function POST(request, { bucket, limiter, now = () => new Date() } = {}) {
  if (!pushEnabled() || !bucket) return json({ error: 'push_disabled' }, 503);
  if (!sameOrigin(request)) return json({ error: 'forbidden' }, 403);
  if (limiter) {
    const key = request.headers.get('CF-Connecting-IP') || 'unknown';
    const { success } = await limiter.limit({ key });
    if (!success) return json({ error: 'rate_limited' }, 429);
  }
  const { body, tooLarge } = await readBody(request);
  if (tooLarge) return json({ error: 'too_large' }, 413);
  const command = parseCommand(body);
  if (command.error) return json({ error: command.error }, 400);

  if (command.action === 'unsubscribe') {
    await bucket.delete(await subscriptionKey(command.endpoint));
    return json({ ok: true });
  }

  if (!(await onCurve(command.record.keys.p256dh))) return json({ error: 'invalid_subscription' }, 400);
  const key = await subscriptionKey(command.record.endpoint);
  const at = now().toISOString();
  let createdAt = at;
  const existing = await bucket.get(key);
  if (existing) {
    try {
      createdAt = String((await existing.json())?.created_at || at);
    } catch {}
  }
  const record = { ...command.record, created_at: createdAt, updated_at: at };
  await bucket.put(key, JSON.stringify(record), { httpMetadata: { contentType: 'application/json' } });
  return json({ ok: true });
}

export function GET() {
  return json({ error: 'method_not_allowed' }, 405);
}
