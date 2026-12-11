// POST /api/subscribe { email, hp? } — registers a self-serve subscriber by
// adding them to your Resend contacts.
//
// Resend's contacts are global (created at POST /contacts). The API key alone
// is required, but we also add the contact to EMAIL_SEGMENT_ID (the segment the
// daily/weekly broadcast sends to) via the `segments` array — otherwise the
// contact is created segment-less and the broadcast fails with 422 "...has no
// contacts". Per-digest selection rides on Resend Topics: EMAIL_TOPIC_ID_DAILY
// and EMAIL_TOPIC_ID_WEEKLY are separate topics, so a "weekly only" signup opts
// the contact OUT of the daily topic while staying in the weekly one (Resend's
// preference page then manages it). Falls back to a single legacy EMAIL_TOPIC_ID.
//
// The key is read server-side only (never reaches the browser). Honeypot +
// validation guard abuse. With no EMAIL_API_KEY the endpoint returns 503 and
// the client hides the form.

import { confirmUnfollow, follow, page, unfollow, watch } from '../lib/follow.js';
import { readerIdFor } from '../lib/reader-id.js';
import { DEFAULT_LOCALE, LOCALES, getLocale, localePath, parseLocale } from '../lib/locales.js';
import { contactPlan, deliverable } from '../lib/email-editions.js';
import { EMAIL_COPY } from '../lib/email-copy.js';
import THEME from '../config/email_theme.json' with { type: 'json' };

export { readerIdFor };

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

// The email edition a signup asked for: a supported language, else the default.
export function subscribeLocale(value) {
  return parseLocale(value);
}

// The send time an English signup asked for: 'us' (11:30 UTC) or the default
// 'kst' (23:00 UTC, the original send). Korean is always 'kst'.
export function subscribeSlot(value, locale = 'en') {
  return locale === 'en' && String(value || '').trim().toLowerCase() === 'us' ? 'us' : 'kst';
}

// The Resend segment for a language + send time, and every edition segment
// that is configured (so a switch can leave the others).
export function editionSegments(env = process.env) {
  const read = (name) => String(env[name] || '').trim();
  const segments = {};
  for (const code of LOCALES) {
    segments[code] = (getLocale(code).email.segment_env || []).map(read).find(Boolean) || '';
  }
  segments.enUs = read('EMAIL_SEGMENT_ID_EN_US');
  return segments;
}

function resendCall(apiKey, method, path, payload) {
  return fetch(`https://api.resend.com${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
    },
    body: payload === undefined ? undefined : JSON.stringify(payload),
  });
}

// Resend allows a few requests per second; a language switch makes up to four.
async function withRateRetry(call) {
  const r = await call();
  if (r.status !== 429) return r;
  await new Promise((resolve) => setTimeout(resolve, 1100));
  return call();
}

// An existing subscriber who signs up again with another language or send
// time switches editions: join the requested edition's segment first, then
// leave the others, so a failure in between never leaves them with no edition.
export async function switchEdition(apiKey, email, targetSegment, otherSegments) {
  const contact = encodeURIComponent(email);
  const added = await withRateRetry(() =>
    resendCall(apiKey, 'POST', `/contacts/${contact}/segments/${encodeURIComponent(targetSegment)}`),
  );
  if (!added.ok && added.status !== 409 && added.status !== 422) {
    return { ok: false, step: 'add', status: added.status };
  }
  for (const other of [].concat(otherSegments || [])) {
    const removed = await withRateRetry(() =>
      resendCall(apiKey, 'DELETE', `/contacts/${contact}/segments/${encodeURIComponent(other)}`),
    );
    if (!removed.ok && removed.status !== 404) {
      return { ok: false, step: 'remove', status: removed.status };
    }
  }
  return { ok: true };
}

// Welcome email for a brand-new subscriber: what arrives and when, and one
// button to the latest brief. Sent once, only when the contact was just
// created, and best-effort: a failure never fails the signup. Needs EMAIL_FROM.
const WELCOME_FONTS = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif";
const INK = Object.fromEntries(Object.entries(THEME.colors).map(([role, [light]]) => [role, light]));
const DARK = Object.fromEntries(Object.entries(THEME.colors).map(([role, [, dark]]) => [role, dark]));
const SIZE = THEME.type;
const WELCOME_DARK_CSS =
  ':root{color-scheme:light dark;supported-color-schemes:light dark}' +
  '@media (prefers-color-scheme: dark){' +
  `.w-bg{background:${DARK.bg}!important}.w-card{background:${DARK.wash}!important;border-color:${DARK.border}!important}` +
  `.w-text{color:${DARK.text}!important}.w-soft{color:${DARK.body}!important}.w-muted{color:${DARK.muted}!important}` +
  `.w-accent{color:${DARK.accent}!important}.w-rule{border-color:${DARK.border}!important}.w-ink{border-color:${DARK.text}!important}` +
  `.w-btn{background:${DARK.text}!important;color:${DARK.bg}!important}}`;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
}

export function welcomeEmail({ from, locale = 'en', weeklyOnly = false, slot = 'kst', siteBase = 'https://www.llm-digest.com' }) {
  const copy = EMAIL_COPY[locale] || EMAIL_COPY.en;
  const t = copy.welcome;
  const when = (slot === 'us' && copy.us_morning?.welcome_times) || t.times;
  const fill = ({ name, text }) => [name, text.replace('{daily}', when.daily).replace('{weekly}', when.weekly)];
  const base = siteBase.replace(/\/$/, '');
  const prefix = localePath(locale, '');
  const latest = `${base}${prefix}${weeklyOnly ? '/weekly' : '/daily'}?utm_source=email&utm_medium=email&utm_campaign=welcome-${locale}`;
  const items = (weeklyOnly ? [t.weekly, t.memory] : [t.daily, t.weekly, t.memory]).map(fill);
  const cta = weeklyOnly ? t.cta_weekly : t.cta;
  const email = getLocale(locale)?.email || {};
  const keepAll = email.keep_all ? ';word-break:keep-all;overflow-wrap:anywhere' : '';
  const fonts = email.font_stack || WELCOME_FONTS;
  const lead = email.lead || 1.55;
  const titleLead = email.title_lead || 1.3;
  const label = email.label_face === 'mono' ? `font-family:${THEME.fonts.mono};` : '';
  const rows = items
    .map(
      ([name, desc], i) =>
        `<tr><td class="w-rule" style="padding:14px 0;${i ? `border-top:1px solid ${INK.border};` : ''}">` +
        `<div class="w-text" style="font-size:${SIZE.headline}px;font-weight:700;line-height:${titleLead};color:${INK.text}">${escapeHtml(name)}</div>` +
        `<div class="w-soft" style="font-size:${SIZE.body}px;line-height:${lead};color:${INK.body};margin-top:3px">${escapeHtml(desc)}</div></td></tr>`,
    )
    .join('');
  const html =
    `<!DOCTYPE html><html lang="${locale}"><head><meta charset="utf-8">` +
    '<meta name="viewport" content="width=device-width, initial-scale=1">' +
    '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">' +
    `<style>${WELCOME_DARK_CSS}</style></head>` +
    `<body class="w-bg" style="margin:0;padding:0;background:${INK.bg};-webkit-text-size-adjust:100%">` +
    `<div style="display:none;max-height:0;overflow:hidden;opacity:0">${escapeHtml(t.preheader)}</div>` +
    `<div class="w-bg" lang="${locale}" style="background:${INK.bg};padding:20px 12px;font-family:${fonts}${keepAll}">` +
    '<div style="max-width:560px;margin:0 auto">' +
    `<div class="w-text" style="font-size:${SIZE.wordmark}px;line-height:1.2;font-weight:800;color:${INK.text}">` +
    `<img src="${base}/logo.png" alt="" width="24" height="24" style="width:24px;height:24px;vertical-align:middle;margin-right:8px;border:0;border-radius:5px">LLM Digest</div>` +
    `<div class="w-ink" style="margin-top:12px;border-top:3px solid ${INK.text}"></div>` +
    `<div class="w-ink" style="margin-top:2px;border-top:1px solid ${INK.text}"></div>` +
    `<div class="w-card" style="margin-top:24px;background:${INK.wash};border:1px solid ${INK.border};border-radius:8px;padding:28px 24px">` +
    `<div class="w-accent" style="${label}font-size:${SIZE.kicker}px;font-weight:600;color:${INK.accent}">${escapeHtml(t.kicker)}</div>` +
    `<h1 class="w-text" style="font-size:${SIZE.display}px;font-weight:800;line-height:${titleLead};margin:6px 0 12px;color:${INK.text}">${escapeHtml(t.title)}</h1>` +
    `<p class="w-soft" style="font-size:${SIZE.headline}px;line-height:${lead};color:${INK.body};margin:0 0 22px">${escapeHtml(t.lead)}</p>` +
    `<div class="w-muted" style="${label}font-size:${SIZE.kicker}px;font-weight:600;color:${INK.muted}">${escapeHtml(t.what_label)}</div>` +
    `<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:4px 0 22px">${rows}</table>` +
    `<a href="${escapeHtml(latest)}" class="w-btn" style="display:block;text-align:center;padding:14px 18px;border-radius:8px;background:${INK.text};color:${INK.bg};font-size:${SIZE.headline}px;font-weight:700;text-decoration:none">${escapeHtml(cta)}&nbsp;→</a>` +
    '</div>' +
    `<p class="w-muted" style="font-size:${SIZE.meta}px;line-height:${lead};color:${INK.muted};margin:16px 4px 4px">${escapeHtml(t.manage)}</p>` +
    `<p class="w-muted" style="font-size:${SIZE.meta}px;line-height:${lead};color:${INK.muted};margin:0 4px">${escapeHtml(t.tagline)} · <a href="${base}${prefix}/" class="w-accent" style="color:${INK.accent};white-space:nowrap">llm-digest.com</a></p>` +
    '</div></div></body></html>';
  const text = [
    t.title,
    '',
    t.lead,
    '',
    ...items.map(([name, desc]) => `${name}: ${desc}`),
    '',
    `${cta}: ${latest}`,
    '',
    t.manage,
  ].join('\n');
  return { from, to: [], subject: t.subject, html, text };
}

async function sendWelcome(apiKey, email, locale, weeklyOnly, slot = 'kst') {
  const from = String(process.env.EMAIL_FROM || '').trim();
  if (!from) return;
  const payload = welcomeEmail({
    from,
    locale,
    weeklyOnly,
    slot,
    siteBase: String(process.env.SITE_BASE_URL || 'https://www.llm-digest.com'),
  });
  payload.to = [email];
  try {
    const r = await resendCall(apiKey, 'POST', '/emails', payload);
    if (!r.ok) console.error('resend welcome failed', r.status);
  } catch (e) {
    console.error('resend welcome failed', String(e).slice(0, 200));
  }
}

// Resend's create-contact upserts: an email that is already a contact answers
// 201 with the existing id, so the create alone cannot tell a new reader from a
// subscriber who signs up again (to change language, send time or cadence).
// Ask first. A reader counts as already subscribed only when the contact is
// subscribed and in a digest edition segment; a storyline follower (followers
// segment only) is a new digest reader. Any lookup failure answers false, so a
// signup never fails on it and at worst sends the welcome email as before.
export async function isDigestSubscriber(apiKey, email, digestSegments) {
  const ids = new Set([].concat(digestSegments || []).filter(Boolean));
  if (!ids.size) return false;
  const contact = encodeURIComponent(email);
  try {
    const found = await withRateRetry(() => resendCall(apiKey, 'GET', `/contacts/${contact}`));
    if (!found.ok) return false;
    const record = await found.json().catch(() => null);
    if (!record || record.unsubscribed === true) return false;
    const listed = await withRateRetry(() => resendCall(apiKey, 'GET', `/contacts/${contact}/segments`));
    if (!listed.ok) return false;
    const body = await listed.json().catch(() => null);
    const data = Array.isArray(body?.data) ? body.data : [];
    return data.some((segment) => ids.has(segment?.id));
  } catch {
    return false;
  }
}

function createContact(apiKey, payload) {
  return fetch('https://api.resend.com/contacts', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  });
}

// GET /api/subscribe?c=&s=&t= is a signed storyline unfollow link
// (lib/follow.js): it asks, and the POST below acts. Plain GETs have nothing
// to serve.
export async function GET(request) {
  const apiKey = String(process.env.EMAIL_API_KEY || '').trim();
  if (!apiKey) return page('Unavailable', 'Story follow emails are not configured.', 503);
  return confirmUnfollow(new URL(request.url), apiKey);
}

export async function POST(request) {

  const apiKey = String(process.env.EMAIL_API_KEY || '').trim();
  const url = new URL(request.url);
  // The unfollow page's button and one-click unsubscribe (RFC 8058) both post
  // to the signed link.
  if (url.searchParams.has('t')) {
    if (!apiKey) return page('Unavailable', 'Story follow emails are not configured.', 503);
    return unfollow(url, apiKey);
  }
  if (!apiKey) {
    return Response.json({ error: 'not_configured' }, { status: 503 });
  }

  let body;
  try {
    body = await request.json();
  } catch {
    body = {};
  }
  body = body || {};
  if (body.action === 'follow') return follow(body, apiKey);
  if (body.action === 'watch') return watch(body, apiKey);

  // Honeypot: a real user leaves this empty; bots fill every field. Report
  // success without touching the provider so the bot learns nothing.
  if (String(body.hp || body.website || '').trim()) {
    return Response.json({ ok: true });
  }

  const email = String(body.email || '').trim().toLowerCase();
  if (!EMAIL_RE.test(email) || email.length > 254) {
    return Response.json({ error: 'invalid_email' }, { status: 400 });
  }

  // Per-digest selection: daily and weekly are separate Resend Topics, so a
  // reader can take "weekly only" (opted out of the daily topic, in the weekly
  // one; Resend's hosted preference page manages it thereafter). The language
  // and send time pick the edition, and lib/email-editions.js its segment and
  // topics: an edition with its own segment (English, Korean) joins it with the
  // shared topics; a topic-routed edition (Russian, US morning) joins the
  // default segment, opted out of the shared topics and in to its own. Every
  // signup also opts out of every other routed edition explicitly, so no reader
  // ever depends on a topic's default. With no routed edition configured this
  // is exactly the original signup.
  const locale = subscribeLocale(body.locale);
  const weeklyOnly = body.weekly_only === true || String(body.weekly_only || '') === 'true';
  const slot = deliverable(DEFAULT_LOCALE, 'us') ? subscribeSlot(body.send_time, locale) : 'kst';
  const plan = contactPlan({ locale, slot, weeklyOnly });
  const segments = editionSegments();
  const segmentId = plan.segmentId;
  const properties = { reader_id: readerIdFor(body.reader_id) };
  if (plan.routing) properties.edition = plan.edition;
  const payload = { email, unsubscribed: false, properties };
  if (plan.topics.length) payload.topics = plan.topics;
  if (segmentId) payload.segments = [{ id: segmentId }];

  const digestSegments = [...new Set([...LOCALES.map((c) => segments[c]), segments.enUs].filter(Boolean))];

  try {
    const wasSubscriber = await isDigestSubscriber(apiKey, email, digestSegments);
    let r = await createContact(apiKey, payload);
    // A 422 can mean "already a contact" or a rejected custom property (e.g. the
    // `reader_id` property isn't defined yet). Retry once without properties so
    // attribution can never cost a signup; a duplicate stays a 409/422.
    if (r.status === 422) {
      const { properties, ...withoutProperties } = payload;
      r = await createContact(apiKey, withoutProperties);
    }

    if (r.ok) {
      // The upsert already wrote the new edition and cadence. A returning
      // subscriber gets no second welcome, and the page records an update,
      // not a new signup.
      if (wasSubscriber) return Response.json({ ok: true, existing: true });
      await sendWelcome(apiKey, email, locale, weeklyOnly, slot);
      return Response.json({ ok: true });
    }
    // 409/422 typically means the contact already exists. It is not always a
    // subscriber: a storyline follow creates the contact in the followers
    // segment only. So the signup joins the digest segment (a member's join
    // answers 409, which is fine), and leaves any other edition segment.
    if (r.status === 409 || r.status === 422) {
      const others = [...new Set([...LOCALES.map((c) => segments[c]), segments.enUs].filter((id) => id && id !== segmentId))];
      if (segmentId) {
        const moved = await switchEdition(apiKey, email, segmentId, others);
        if (!moved.ok) {
          console.error('resend edition switch failed', moved.step, moved.status);
          return Response.json({ error: 'provider_error', status: moved.status }, { status: 502 });
        }
      }
      // Topic-routed editions: a returning reader's topics decide which edition
      // they get, so write the whole plan again (it also records the edition).
      if (plan.routing) {
        const contact = encodeURIComponent(email);
        const t = await withRateRetry(() => resendCall(apiKey, 'PATCH', `/contacts/${contact}/topics`, plan.topics));
        if (!t.ok) {
          console.error('resend topic switch failed', t.status);
          return Response.json({ error: 'provider_error', status: t.status }, { status: 502 });
        }
        await withRateRetry(() => resendCall(apiKey, 'PATCH', `/contacts/${contact}`, { properties: { edition: plan.edition } })).catch(() => null);
      }
      return Response.json(wasSubscriber ? { ok: true, existing: true } : { ok: true });
    }
    const detail = await r.text().catch(() => '');
    // Surface the upstream status in the Vercel function logs — the usual cause
    // is a "Sending access" API key that can't write contacts (needs Full access).
    console.error('resend create-contact failed', r.status, detail.slice(0, 300));
    return Response.json(
      { error: 'provider_error', status: r.status, detail: detail.slice(0, 200) },
      { status: 502 }
    );
  } catch (e) {
    return Response.json(
      { error: 'provider_unreachable', detail: String(e).slice(0, 200) },
      { status: 502 }
    );
  }
}
