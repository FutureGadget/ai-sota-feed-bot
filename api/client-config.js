import { deliverable } from '../lib/email-editions.js';
import { DEFAULT_LOCALE, LOCALES } from '../lib/locales.js';

export async function GET(request) {

  const defaultPostHogKey = 'phc_frYL2od402eAmmxvKFZXbb4pbLNCZpI82mPW9VVAOHu';
  const key = String(process.env.POSTHOG_PROJECT_API_KEY || defaultPostHogKey).trim();
  // Reverse-proxied through the llm-digest-proxy-worker Cloudflare Worker
  // (assets.llm-digest.com) so ingestion/asset requests are first-party.
  const host = String(process.env.POSTHOG_HOST || 'https://assets.llm-digest.com').trim();
  // ui_host must stay PostHog's real domain (never the proxy) so in-app
  // features like the toolbar link back to the actual PostHog UI.
  const uiHost = String(process.env.POSTHOG_UI_HOST || 'https://us.posthog.com').trim();
  const enabledFlag = String(process.env.POSTHOG_ENABLED || '1').trim().toLowerCase();
  const enabled = !['0', 'false', 'off'].includes(enabledFlag) && !!key;

  // Optional external email-digest signup page (e.g. an RSS-to-email form); the
  // subscribe menu shows an outbound email link only when this is configured.
  const emailSignup = String(process.env.DIGEST_EMAIL_SIGNUP_URL || '').trim();
  // In-page subscribe (POST /api/subscribe → Resend contacts). Resend contacts
  // are global, so registration needs only the API key — no audience/segment id
  // (a segment id is a send-time concern). Enabled when the key is present.
  const emailSubscribeEnabled = !!String(process.env.EMAIL_API_KEY || '').trim();
  // Send times a signup can pick: 'us' (11:30 UTC, English) only once that
  // edition has a segment or its topics; 'kst' (23:00 UTC) always. Languages:
  // the default plus every edition that is delivered.
  const emailSendSlots = deliverable(DEFAULT_LOCALE, 'us') ? ['kst', 'us'] : ['kst'];
  const emailLocales = LOCALES.filter((c) => c === DEFAULT_LOCALE || deliverable(c));

  // Web Push (api/push.js): the application server key's public half. Null
  // keeps every notifications surface hidden.
  const vapidPublicKey = String(process.env.VAPID_PUBLIC_KEY || '').trim();

  return Response.json({
    posthog: {
      enabled,
      host,
      ui_host: uiHost,
      defaults: '2026-05-30',
      project_api_key: enabled ? key : null,
    },
    digest: {
      email_signup_url: /^https:\/\//.test(emailSignup) ? emailSignup : null,
      email_subscribe_enabled: emailSubscribeEnabled,
      email_send_slots: emailSendSlots,
      email_locales: emailLocales,
    },
    push: {
      vapid_public_key: vapidPublicKey || null,
    },
  });
}
