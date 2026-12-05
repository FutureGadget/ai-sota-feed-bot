// Web Push for the installed app: the opt-in card, the Editor's Desk section,
// and keeping this browser's subscription record (POST /api/push) in step
// with its switches, Watchlist and follows.
//
// Lazy-loaded with site-chrome.js's ?v= by window.aiFeedPush, which decides
// where push can work (support) before this module loads. The permission
// prompt must start inside the tap, so every tap handler here calls
// Notification.requestPermission() before anything it awaits.
// Spec: docs/product-specs/push-notifications.md.

// UI text comes from the page's dictionary (global t(), written by
// pipeline/render_home.py) where the page has one. tests/test_ui_dictionary.py
// pins every English fallback to config/ui/en.json.
const tr = (key, fallback, vars) => {
  // t() answers a key it lacks with the key. An older copy of the page lacks
  // the keys added since it was built, so the English text stands in.
  const found = typeof globalThis.t === "function" ? globalThis.t(key) : key;
  const text = found === key ? fallback : found;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

export const PUSH_KEY = "ai_feed_push_v1"; // { on, prefs, locale, synced }
export const CARD_DISMISSED_KEY = "ai_feed_push_card_dismissed_v1";
// Fired on window when notifications turn on, from the card or the Desk.
export const PUSH_ON_EVENT = "ai-feed-push-on";
// How long the card's "Notifications are on" line stays before the card goes.
export const CARD_CONFIRM_MS = 2500;
export const TRIGGERS = ["front", "watch", "storylines", "recaps"]; // api/push.js TRIGGERS
const WATCH_KEY = "ai_feed_watchlist_v1";
const FOLLOWS_KEY = "ai_feed_storyline_follows_v1";
const LOCALE_PATH = /^\/(ko|ru|zh-tw)(?:\/|$)/;

const capture = (event, props) => {
  try {
    globalThis.aiFeedPostHog?.capture?.(event, props);
  } catch {}
};

// ------------------------------------------------------------------- state
export const defaultPrefs = () => ({ paused: false, front: true, watch: true, storylines: true, recaps: true });

export function readState(storage = globalThis.localStorage) {
  let raw = null;
  try {
    raw = JSON.parse(storage.getItem(PUSH_KEY));
  } catch {}
  const prefs = { ...defaultPrefs() };
  for (const name of ["paused", ...TRIGGERS]) {
    if (typeof raw?.prefs?.[name] === "boolean") prefs[name] = raw.prefs[name];
  }
  return {
    on: raw?.on === true,
    prefs,
    locale: typeof raw?.locale === "string" ? raw.locale : "",
    synced: typeof raw?.synced === "string" ? raw.synced : "",
  };
}

export function writeState(state, storage = globalThis.localStorage) {
  try {
    storage.setItem(PUSH_KEY, JSON.stringify(state));
  } catch {}
}

const storedSlugs = (key, storage) => {
  try {
    const value = JSON.parse(storage.getItem(key));
    return value && typeof value === "object" && !Array.isArray(value) ? Object.keys(value) : [];
  } catch {
    return [];
  }
};

// The page's language where the reader chose it (pages with a full UI
// dictionary), else the one stored when notifications were turned on, else
// the path's. An English-only story page never moves a Korean reader.
export function readerLocale(state, { ui = globalThis.UI, pathname = globalThis.location?.pathname || "/" } = {}) {
  return ui?.locale || state.locale || LOCALE_PATH.exec(pathname)?.[1] || "en";
}

export function subscriptionBody(subscription, state, { storage = globalThis.localStorage, timeZone } = {}) {
  const json = typeof subscription.toJSON === "function" ? subscription.toJSON() : subscription;
  return {
    action: "subscribe",
    subscription: { endpoint: json.endpoint, keys: { p256dh: json.keys?.p256dh, auth: json.keys?.auth } },
    locale: state.locale,
    time_zone: timeZone || Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    prefs: state.prefs,
    watch: storedSlugs(WATCH_KEY, storage),
    follows: storedSlugs(FOLLOWS_KEY, storage),
  };
}

export function applicationServerKey(base64url) {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - (base64url.length % 4)) % 4);
  return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
}

// ------------------------------------------------------------------ server
// Only a key is remembered: a failed fetch or an empty key is asked again on
// the next Desk open.
let configPromise = null;
export function vapidKey() {
  configPromise ||= fetch("/api/client-config", { headers: { accept: "application/json" } })
    .then((r) => (r.ok ? r.json() : null))
    .then((config) => config?.push?.vapid_public_key || null, () => null)
    .then((key) => {
      if (!key) configPromise = null;
      return key;
    });
  return configPromise;
}

const post = (body, { keepalive = false } = {}) =>
  fetch("/api/push", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    keepalive,
  }).then((r) => r.ok, () => false);

const workerRegistration = async () =>
  (await navigator.serviceWorker.getRegistration("/")) || (await navigator.serviceWorker.register("/sw.js"));

const madeWith = (subscription, key) => {
  const used = subscription.options?.applicationServerKey;
  if (!used) return true;
  const a = new Uint8Array(used);
  const b = applicationServerKey(key);
  return a.length === b.length && a.every((byte, i) => byte === b[i]);
};

// The browser's subscription, made with the server's current key. A
// subscription made with a rotated-out key can never receive, so it is
// replaced.
async function browserSubscription({ create }) {
  const registration = await workerRegistration();
  await navigator.serviceWorker.ready;
  const existing = await registration.pushManager.getSubscription();
  if (!create) return existing;
  const key = await vapidKey();
  if (!key) return existing;
  if (existing && madeWith(existing, key)) return existing;
  if (existing) await existing.unsubscribe();
  return registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: applicationServerKey(key) });
}

// Every change to ai_feed_push_v1 and to the server record runs in this one
// queue, so a sync that started before a switch flipped can never write the
// old value back, and a sync cannot recreate a record turnOff just deleted.
let queue = Promise.resolve();
const serial = (task) => {
  const run = queue.then(task);
  queue = run.catch(() => {});
  return run;
};

// Sends the record when anything in it changed since the last send. It
// converges to one record that matches this browser.
async function syncNow({ keepalive = false } = {}) {
  const state = readState();
  if (!state.on) return "off";
  if (globalThis.Notification?.permission !== "granted") {
    // Turned off in the system settings: forget it here too.
    writeState({ ...state, on: false, synced: "" });
    return "revoked";
  }
  const subscription = await browserSubscription({ create: true });
  if (!subscription) return "failed";
  const locale = readerLocale(state);
  const body = subscriptionBody(subscription, { ...state, locale });
  const fingerprint = JSON.stringify(body);
  if (fingerprint === state.synced) return "current";
  if (!(await post(body, { keepalive }))) return "failed";
  writeState({ ...readState(), locale, synced: fingerprint });
  return "synced";
}

export function sync(options) {
  return serial(() => syncNow(options)).catch(() => "failed");
}

// The tap that turns notifications on. Returns on | blocked | dismissed | failed.
export function turnOn(surface) {
  let asked;
  try {
    asked = Promise.resolve(Notification.requestPermission());
  } catch (error) {
    asked = Promise.reject(error);
  }
  return asked
    .then((permission) => {
      if (permission === "denied") return "blocked";
      if (permission !== "granted") return "dismissed";
      return serial(async () => {
        const state = readState();
        writeState({ ...state, on: true, locale: readerLocale(state), synced: "" });
        const result = await syncNow();
        if (result !== "synced" && result !== "current") {
          writeState({ ...readState(), on: false, synced: "" });
          return "failed";
        }
        capture("push_enabled", { surface });
        globalThis.dispatchEvent?.(new CustomEvent(PUSH_ON_EVENT, { detail: { surface } }));
        return "on";
      });
    })
    .catch(() => "failed");
}

export function turnOff() {
  return serial(async () => {
    const subscription = await browserSubscription({ create: false }).catch(() => null);
    if (subscription) {
      if (!(await post({ action: "unsubscribe", endpoint: subscription.endpoint }))) return false;
      await subscription.unsubscribe().catch(() => {});
    }
    writeState({ ...readState(), on: false, synced: "" });
    capture("push_disabled", {});
    return true;
  }).catch(() => false);
}

export function setPref(name, value) {
  return serial(async () => {
    const state = readState();
    const previous = state.prefs[name];
    writeState({ ...state, prefs: { ...state.prefs, [name]: value } });
    if ((await syncNow()) === "failed") {
      const now = readState();
      writeState({ ...now, prefs: { ...now.prefs, [name]: previous } });
      return false;
    }
    capture("push_prefs_changed", { pref: name, value });
    return true;
  }).catch(() => false);
}

// Watch and follow changes happen on other pages' scripts; the record catches
// up when the reader leaves the page and on the next load.
export function keepInStep() {
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "hidden") sync({ keepalive: true });
  });
  globalThis.addEventListener?.("storage", (event) => {
    if ([WATCH_KEY, FOLLOWS_KEY, PUSH_KEY].includes(event.key)) sync();
  });
  return sync();
}

// ---------------------------------------------------------------------- UI
function element(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

const button = (label, className) => {
  const el = element("button", className, label);
  el.type = "button";
  return el;
};

const status = (slot, text, isError) => {
  const line = element("p", isError ? "site-transfer-status is-error" : "site-transfer-status", text);
  line.setAttribute("role", "status");
  slot.replaceChildren(line);
};

const OUTCOME_TEXT = {
  blocked: () => tr("push.blocked", "Notifications are blocked for LLM Digest. Allow them in Settings, then try again."),
  failed: () => tr("push.failed", "Couldn't turn on notifications. Check your connection and try again."),
};

// The installed app's one-time offer, under the site header where the Paste
// card would be. window.aiFeedPush decides it may show; it stays away while
// the server has no push key, since a granted permission could not be used and
// the card could never be offered again.
export async function mountPushCard() {
  if (!(await vapidKey())) return null;
  if (document.querySelector(".site-push-card, .site-transfer-card")) return null;
  const bar = document.querySelector(".site-chrome");
  if (!bar) return null;
  const card = element("section", "site-transfer-card site-push-card");
  const title = element("h2", "", tr("push.cardTitle", "Get notified about front-page stories and your Watchlist"));
  title.id = "site-push-card-title";
  card.setAttribute("aria-labelledby", title.id);
  const body = element(
    "p",
    "site-transfer-card-body",
    tr("push.cardBody", "One notification at a time, quiet from 10\u00a0pm to 7\u00a0am. Change it anytime in Editor's Desk.")
  );
  const actions = element("div", "site-transfer-actions");
  const on = button(tr("push.turnOn", "Turn on"), "site-transfer-primary");
  const later = button(tr("transfer.notNow", "Not now"), "site-transfer-quiet");
  actions.append(on, later);
  const slot = element("div", "site-transfer-slot");
  card.append(title, body, actions, slot);

  const close = () => {
    globalThis.removeEventListener(PUSH_ON_EVENT, onElsewhere);
    card.remove();
  };
  // Turned on from the Desk while the card is up: nothing left to offer.
  const onElsewhere = (event) => {
    if (event.detail?.surface !== "card") close();
  };
  globalThis.addEventListener(PUSH_ON_EVENT, onElsewhere);

  on.addEventListener("click", () => {
    on.disabled = true;
    turnOn("card").then((outcome) => {
      if (outcome === "on") {
        actions.hidden = true;
        body.hidden = true;
        status(slot, tr("push.turnedOn", "Notifications are on. Change them anytime in Editor's Desk."), false);
        setTimeout(close, CARD_CONFIRM_MS);
        return;
      }
      on.disabled = false;
      if (OUTCOME_TEXT[outcome]) status(slot, OUTCOME_TEXT[outcome](), true);
    });
  });
  later.addEventListener("click", () => {
    try {
      localStorage.setItem(CARD_DISMISSED_KEY, String(Date.now()));
    } catch {}
    close();
  });
  bar.after(card);
  return card;
}

const ROWS = [
  ["front", () => tr("push.front", "Front page"), () => tr("push.frontHint", "A story joins the top five")],
  ["watch", () => tr("push.watch", "Watchlist"), () => tr("push.watchHint", "New stories about topics you watch")],
  ["storylines", () => tr("push.storylines", "Followed storylines"), () => tr("push.storylinesHint", "A storyline you follow gets a new story")],
  ["recaps", () => tr("push.recaps", "Daily and weekly recaps"), () => tr("push.recapsHint", "A new recap is out")],
];

function switchRow(label, hint, checked) {
  const row = element("label", "site-push-row");
  const text = element("span", "site-push-text");
  text.append(element("span", "site-push-label", label));
  if (hint) text.append(element("span", "site-push-desc", hint));
  const input = element("input", "site-push-switch");
  input.type = "checkbox";
  input.setAttribute("role", "switch");
  input.checked = checked;
  row.append(text, input);
  return { row, input };
}

// Fills the Desk's Notifications section once; a later Desk open redraws it
// from the stored state unless a change is still being saved. support is
// window.aiFeedPush's: "ready" or "needs-app". Hidden while the server has no
// push key.
const desks = new WeakMap(); // section -> redraw
export async function renderDeskSection(section, { support, startInstall } = {}) {
  if (desks.has(section)) return desks.get(section)();
  if (!(await vapidKey())) {
    section.hidden = true;
    return;
  }
  if (desks.has(section)) return desks.get(section)();
  const heading = element("p", "site-nav-group-label", tr("push.title", "Notifications"));
  const body = element("div", "site-push-body");
  const slot = element("div", "site-transfer-slot");
  section.replaceChildren(heading, body, slot);
  section.hidden = false;

  if (support !== "ready") {
    const hint = element(
      "p",
      "site-transfer-hint",
      tr("push.needsApp", "On iPhone, notifications work in the Home Screen app. Add LLM Digest to your Home Screen, open it there, and turn them on in Editor's Desk.")
    );
    const add = button(tr("install.buttonIos", "Add to Home Screen"), "site-transfer-quiet");
    add.addEventListener("click", () => startInstall?.());
    const actions = element("div", "site-transfer-actions");
    actions.append(add);
    body.replaceChildren(hint, actions);
    desks.set(section, () => {});
    return;
  }

  let busy = false;
  const settle = () => {
    busy = false;
    draw();
  };

  const draw = () => {
    const state = readState();
    const blocked = globalThis.Notification?.permission === "denied";
    const hint = element(
      "p",
      "site-transfer-hint",
      tr("push.hint", "Front-page stories, your Watchlist and the storylines you follow. Several at once arrive as one, and nothing comes between 10\u00a0pm and 7\u00a0am.")
    );
    const master = switchRow(tr("push.master", "Notifications on this device"), "", state.on && !blocked);
    master.row.classList.add("is-master");
    master.input.disabled = blocked && !state.on;
    const parts = [hint, master.row];
    if (blocked && !state.on) status(slot, OUTCOME_TEXT.blocked(), true);

    master.input.addEventListener("change", () => {
      slot.replaceChildren();
      master.input.disabled = true;
      busy = true;
      if (master.input.checked) {
        turnOn("desk").then((outcome) => {
          settle();
          if (OUTCOME_TEXT[outcome]) status(slot, OUTCOME_TEXT[outcome](), true);
        });
      } else {
        turnOff().then((ok) => {
          settle();
          if (!ok) status(slot, tr("push.saveFailed", "Couldn't save this change. Check your connection and try again."), true);
        });
      }
    });

    if (state.on) {
      const list = element("div", "site-push-list");
      const hasWatch = (() => {
        try {
          return Object.keys(JSON.parse(localStorage.getItem(WATCH_KEY)) || {}).length > 0;
        } catch {
          return false;
        }
      })();
      const rows = [
        ...ROWS.map(([name, label, hintText]) => [
          name,
          switchRow(label(), name === "watch" && !hasWatch ? tr("push.watchEmpty", "Watch a topic from any story to get these") : hintText(), state.prefs[name]),
        ]),
        ["paused", switchRow(tr("push.pause", "Pause notifications"), tr("push.pauseHint", "Keep these settings and send nothing until you turn this off"), state.prefs.paused)],
      ];
      for (const [name, { row, input }] of rows) {
        if (name !== "paused" && state.prefs.paused) row.classList.add("is-paused");
        input.addEventListener("change", () => {
          slot.replaceChildren();
          rows.forEach(([, r]) => (r.input.disabled = true));
          busy = true;
          setPref(name, input.checked).then((ok) => {
            settle();
            if (!ok) status(slot, tr("push.saveFailed", "Couldn't save this change. Check your connection and try again."), true);
          });
        });
        list.append(row);
      }
      parts.push(list);
    }
    body.replaceChildren(...parts);
  };
  desks.set(section, () => {
    if (busy) return;
    slot.replaceChildren();
    draw();
  });
  draw();
}
