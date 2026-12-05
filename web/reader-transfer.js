// Move reading data between browsers, and into the iPhone Home Screen app.
//
// iOS gives a Home Screen web app its own empty storage, so saved stories, the
// Watchlist, follows and the reader id stay in Safari. This module turns the
// localStorage keys that hold a reader's own choices into one pasteable code
// and merges such a code into another browser's storage.
//
// Lazy-loaded with site-chrome.js's ?v=. A clipboard call has to start inside
// the tap, before this module can load, so web/site-chrome.js starts it
// (window.aiFeedTransfer) and hands the promise here; this module shows the
// outcome. Pure functions are exported for tests/test_reader_transfer.mjs.
// Spec: docs/product-specs/reader-data-transfer.md.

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

// ---------------------------------------------------------------- registry
// The single owner of what moves. Each localStorage key a page writes has one
// entry here or in NOT_TRANSFERRED; tests/test_reader_transfer_registry.py
// fails when a key in the code is in neither, so a new key forces a decision.
//
// kind is how an incoming value joins this browser's value:
//   json      objects join key by key, arrays join item by item, else local wins
//   flag      "1" when either side is "1"
//   latest    the larger number
//   identity  the reader id; adopted only on a fresh browser
//   keep      local when set, else incoming (limited to `allow` when given)
// label names the count shown in the result message. maxEntries caps the
// entries after the join. startup marks a key the pages write by themselves on
// load (found by loading a fresh browser: nav-updates.js writes the editorial
// state, the home page writes the theme), so it does not make a browser count
// as used.
export const TRANSFER_KEYS = {
  ai_feed_saved_items_v1: { kind: "json", label: "saved" }, // { itemKey: item }
  ai_feed_hidden_items_v1: { kind: "json" }, // { itemKey: item }
  ai_feed_feedback_v1: { kind: "json" }, // { itemKey: signal }
  ai_feed_pinned_labels_v1: { kind: "json" }, // [label, ...]
  ai_feed_storyline_follows_v1: { kind: "json", label: "follows" }, // { slug: { ... } }
  ai_feed_storyline_email_follows_v1: { kind: "json" }, // { slug: ISO time }
  ai_feed_watchlist_v1: { kind: "json", label: "watch", maxEntries: 25 }, // { slug: { added_at, seen } }
  ai_feed_watch_email_v1: { kind: "json" }, // { slugs: [slug, ...], at }
  ai_feed_topic_reads_v1: { kind: "json" }, // { slug: ms }
  ai_feed_editorial_state_v2: { kind: "json", startup: true }, // { schema, baseline, seen }
  ai_feed_email_subscribed_v1: { kind: "flag" },
  ai_feed_subscribe_nudge_done_v1: { kind: "flag" },
  ai_feed_onboarding_done_v1: { kind: "flag" },
  ai_feed_last_visit_at: { kind: "latest" }, // ms
  ai_feed_anon_user_id: { kind: "identity" },
  theme: { kind: "keep", allow: ["light", "dark"], startup: true }, // the page writes its default on load
  weekly_view_mode: { kind: "keep", allow: ["scan", "detailed"] },
  ai_feed_language_choice_v1: { kind: "keep" }, // the language the reader kept or chose
};

// Keys that are read or written but never move, with the reason.
export const NOT_TRANSFERRED = {
  ai_feed_visit_session_at: "session marker",
  ai_feed_catchup_open: "UI open state",
  ai_feed_catchup_dismissed: "per-visit dismissal",
  ai_feed_pool_open: "UI open state",
  ai_feed_tuning_banner_dismissed: "per-browser banner",
  ai_feed_editor_desk_dismissed_v1: "per-visit dismissal (sessionStorage, key prefix)",
  ai_feed_skill_lab_promo_seen_v1: "per-item promo flag (key prefix)",
  ai_feed_transfer_card_dismissed_v1: "this feature's own Paste card, per Home Screen app",
  ai_feed_visit_days_v1: "per-browser visit record; the Home Screen app starts its own",
  ai_feed_install_card_dismissed_v1: "per-browser dismissal of the install card",
  ai_feed_install_launched_v1: "per-install first-launch marker",
  ai_feed_push_v1: "this device's own push subscription and its switches",
  ai_feed_push_card_dismissed_v1: "per-app dismissal of the notifications card",
  ai_feed_brief_order_choice_v1: "today's answer on the unlinked Brief order check, per browser",
  bubbleBuddy: "per-session mascot dismissal (sessionStorage)",
};

export const CARD_DISMISSED_KEY = "ai_feed_transfer_card_dismissed_v1";

const MAX_DECODED_BYTES = 1024 * 1024;
const MAX_CODE_CHARS = 2 * 1024 * 1024;
const READER_ID_RE = /^anon_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const LABELS = ["saved", "watch", "follows"];

// ------------------------------------------------------------------- merge
const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const isSet = (value) => value !== undefined && value !== null && value !== "";
const parse = (raw) => {
  try {
    return typeof raw === "string" ? JSON.parse(raw) : undefined;
  } catch {
    return undefined;
  }
};
const entryCount = (value) => (Array.isArray(value) ? value.length : isObject(value) ? Object.keys(value).length : 0);

// local first, then what only incoming has. "__proto__" never moves.
function mergeJson(local, incoming) {
  if (isObject(local) && isObject(incoming)) {
    const out = {};
    for (const key of Object.keys(local)) if (key !== "__proto__") out[key] = local[key];
    for (const key of Object.keys(incoming)) {
      if (key === "__proto__") continue;
      out[key] = Object.hasOwn(out, key) ? mergeJson(out[key], incoming[key]) : incoming[key];
    }
    return out;
  }
  if (Array.isArray(local) && Array.isArray(incoming)) {
    const seen = new Set(local.map((item) => JSON.stringify(item)));
    const out = [...local];
    for (const item of incoming) {
      const id = JSON.stringify(item);
      if (!seen.has(id)) {
        seen.add(id);
        out.push(item);
      }
    }
    return out;
  }
  return isSet(local) ? local : incoming;
}

function capEntries(value, max) {
  if (!max) return value;
  if (Array.isArray(value)) return value.slice(0, max);
  if (isObject(value)) return Object.fromEntries(Object.entries(value).slice(0, max));
  return value;
}

function mergeKey(spec, local, incoming, fresh) {
  switch (spec.kind) {
    case "json": {
      const incomingValue = parse(incoming);
      if (incomingValue === undefined) return local;
      const localValue = parse(local);
      if (localValue === undefined) return JSON.stringify(capEntries(incomingValue, spec.maxEntries));
      const merged = capEntries(mergeJson(localValue, incomingValue), spec.maxEntries);
      // Keep the stored text when nothing joined, so storage is not rewritten.
      return JSON.stringify(merged) === JSON.stringify(localValue) ? local : JSON.stringify(merged);
    }
    case "flag":
      return local === "1" || incoming === "1" ? "1" : local;
    case "latest": {
      const a = Number(local);
      const b = Number(incoming);
      if (Number.isFinite(a) && Number.isFinite(b)) return String(Math.max(a, b));
      return Number.isFinite(b) && isSet(incoming) ? incoming : local;
    }
    case "identity":
      return fresh && READER_ID_RE.test(String(incoming)) ? incoming : local;
    case "keep":
      if (isSet(local)) return local;
      return !spec.allow || spec.allow.includes(incoming) ? incoming : local;
    default:
      return local;
  }
}

// Both stores are { key: rawString }. next holds every registry key that ends
// with a value; counts say how many saved stories, watched topics and followed
// storylines this import added.
export function mergeStores(local, incoming, { fresh = false } = {}) {
  const next = {};
  const counts = Object.fromEntries(LABELS.map((label) => [label, 0]));
  for (const [key, spec] of Object.entries(TRANSFER_KEYS)) {
    const mine = local[key];
    const theirs = incoming[key];
    let merged = mine;
    if (isSet(theirs)) {
      try {
        merged = mergeKey(spec, mine, theirs, fresh);
      } catch {
        merged = mine; // a value too deep or odd to join is skipped, never fatal
      }
    }
    if (merged === undefined) continue;
    next[key] = merged;
    if (spec.label && merged !== mine) {
      counts[spec.label] += Math.max(0, entryCount(parse(merged)) - entryCount(parse(mine)));
    }
  }
  return { next, counts };
}

// A browser is fresh until the reader has made a choice in it. The reader id,
// the last-visit time, keys the pages write on load and flags do not count: a
// flag only records a dismissed prompt, such as the topic picker the Home
// Screen app shows on its first launch.
const NOT_A_CHOICE = new Set(["identity", "latest", "flag"]);
export function isFreshStore(store) {
  return !Object.entries(TRANSFER_KEYS).some(([key, spec]) => isSet(store[key]) && !NOT_A_CHOICE.has(spec.kind) && !spec.startup);
}

// Saved stories, watched topics or followed storylines: what the reader would
// miss. The Paste card and the install tap's copy key off this.
export function hasReadingData(store) {
  const counts = countStore(store);
  return LABELS.some((label) => counts[label] > 0);
}

export function countStore(store) {
  const counts = Object.fromEntries(LABELS.map((label) => [label, 0]));
  for (const [key, spec] of Object.entries(TRANSFER_KEYS)) {
    if (spec.label && isSet(store[key])) counts[spec.label] += entryCount(parse(store[key]));
  }
  return counts;
}

// -------------------------------------------------------------------- code
const fail = (code) => new Error(code);

function toBase64Url(bytes) {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function fromBase64Url(text) {
  if (!/^[A-Za-z0-9_-]*$/.test(text)) throw fail("damaged");
  const padded = text.replace(/-/g, "+").replace(/_/g, "/");
  try {
    const binary = atob(padded + "=".repeat((4 - (padded.length % 4)) % 4));
    return Uint8Array.from(binary, (char) => char.charCodeAt(0));
  } catch {
    throw fail("damaged");
  }
}

const canCompress = () => {
  try {
    return typeof CompressionStream === "function" && Boolean(new CompressionStream("deflate-raw"));
  } catch {
    return false;
  }
};

async function deflateRaw(bytes) {
  const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream("deflate-raw"));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

// Stops reading past the cap, so a small code cannot inflate into memory.
async function inflateRaw(bytes) {
  if (typeof DecompressionStream !== "function") throw fail("damaged");
  const reader = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate-raw")).getReader();
  const chunks = [];
  let total = 0;
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      total += value.length;
      if (total > MAX_DECODED_BYTES) {
        await reader.cancel().catch(() => {});
        throw fail("too_large");
      }
      chunks.push(value);
    }
  } catch (error) {
    throw error?.message === "too_large" ? error : fail("damaged");
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.length;
  }
  return out;
}

// store is { key: rawString }; only registry keys that hold a value go in.
export async function encodeTransfer(store) {
  const keys = {};
  for (const key of Object.keys(TRANSFER_KEYS)) if (typeof store[key] === "string" && store[key] !== "") keys[key] = store[key];
  const json = new TextEncoder().encode(JSON.stringify({ v: 1, at: new Date().toISOString(), keys }));
  return canCompress() ? `LDT1.${toBase64Url(await deflateRaw(json))}` : `LDT0.${toBase64Url(json)}`;
}

// Throws Error whose message is not_a_code, damaged, too_large or newer_version.
export async function decodeTransfer(text) {
  const code = String(text ?? "").replace(/\s+/g, "");
  const prefix = code.slice(0, 5);
  if (prefix !== "LDT1." && prefix !== "LDT0.") throw fail("not_a_code");
  if (code.length > MAX_CODE_CHARS) throw fail("too_large");
  const bytes = fromBase64Url(code.slice(5));
  const json = prefix === "LDT1." ? await inflateRaw(bytes) : bytes;
  if (json.length > MAX_DECODED_BYTES) throw fail("too_large");
  let payload;
  try {
    payload = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(json));
  } catch {
    throw fail("damaged");
  }
  if (!isObject(payload) || !isObject(payload.keys)) throw fail("damaged");
  if (typeof payload.v === "number" && payload.v > 1) throw fail("newer_version");
  if (payload.v !== 1) throw fail("damaged");
  const store = {};
  for (const [key, value] of Object.entries(payload.keys)) {
    if (typeof value !== "string") throw fail("damaged");
    if (Object.prototype.hasOwnProperty.call(TRANSFER_KEYS, key)) store[key] = value;
  }
  return { store };
}

// ----------------------------------------------------------------- storage
export function readStore(storage = globalThis.localStorage) {
  const store = {};
  for (const key of Object.keys(TRANSFER_KEYS)) {
    try {
      const value = storage.getItem(key);
      if (value !== null) store[key] = value;
    } catch {}
  }
  return store;
}

// Decode a pasted code and write the merge. Returns { counts, changed }.
export async function importTransfer(text, storage = globalThis.localStorage) {
  const { store: incoming } = await decodeTransfer(text);
  const local = readStore(storage);
  const { next, counts } = mergeStores(local, incoming, { fresh: isFreshStore(local) });
  let changed = 0;
  try {
    for (const [key, value] of Object.entries(next)) {
      if (value === local[key]) continue;
      storage.setItem(key, value);
      changed += 1;
    }
  } catch {
    throw fail("storage");
  }
  return { counts, changed };
}

// ---------------------------------------------------------------- messages
const listOf = (names) => {
  try {
    return new Intl.ListFormat(globalThis.document?.documentElement?.lang || "en", { type: "conjunction" }).format(names);
  } catch {
    return names.join(", ");
  }
};

// "saved stories and Watchlist": what a copy holds.
export function partsText(counts) {
  const names = [];
  if (counts.saved) names.push(tr("transfer.partSaved", "saved stories"));
  if (counts.watch) names.push(tr("transfer.partWatch", "Watchlist"));
  if (counts.follows) names.push(tr("transfer.partFollows", "followed storylines"));
  return listOf(names);
}

// "4 saved stories and 3 watched topics": what an import added.
export function addedText(counts) {
  const { saved: s, watch: w, follows: f } = counts;
  const names = [];
  if (s) names.push(s === 1 ? tr("transfer.countSavedOne", "{n} saved story", { n: s }) : tr("transfer.countSavedMany", "{n} saved stories", { n: s }));
  if (w) names.push(w === 1 ? tr("transfer.countWatchOne", "{n} watched topic", { n: w }) : tr("transfer.countWatchMany", "{n} watched topics", { n: w }));
  if (f) {
    names.push(
      f === 1 ? tr("transfer.countFollowsOne", "{n} followed storyline", { n: f }) : tr("transfer.countFollowsMany", "{n} followed storylines", { n: f })
    );
  }
  return listOf(names);
}

export function copiedMessage(counts, { forApp = false } = {}) {
  return forApp
    ? tr("transfer.copiedForApp", "Copied your {what}. You'll paste them in the app.", { what: partsText(counts) })
    : tr("transfer.copied", "Copied. Now paste it in the other browser or the app.");
}

export function importMessage({ counts, changed }) {
  if (!changed) return tr("transfer.nothingNew", "Nothing new to add. It is already here.");
  const what = addedText(counts);
  return what ? tr("transfer.added", "Added {what}. Reloading.", { what }) : tr("transfer.addedOther", "Added your reading data. Reloading.");
}

const errorText = (code, inApp) => {
  switch (code) {
    case "not_a_code":
      return inApp
        ? tr("transfer.noCodeApp", "In Safari, open Editor's Desk and tap Copy reading data, then come back.")
        : tr("transfer.noCode", "Nothing to paste yet. In the other browser, open Editor's Desk and tap Copy reading data, then come back.");
    case "too_large":
      return tr("transfer.errorTooLarge", "That is too large to add.");
    case "newer_version":
      return tr("transfer.errorNewer", "That came from a newer version of the site. Reload this page and try again.");
    case "storage":
      return tr("transfer.errorStorage", "This browser would not save it. Check that it allows site data.");
    default:
      return tr("transfer.errorDamaged", "That copy looks damaged or cut off. Copy it again.");
  }
};

// ------------------------------------------------------------------- flows
const capture = (event, props) => {
  try {
    globalThis.aiFeedPostHog?.capture?.(event, props);
  } catch {}
};

const RELOAD_DELAY_MS = 1600;

// Imports pasted text and reports through say(text, isError). Returns
// "imported" (a reload follows, because pages read storage once at start-up),
// "nothing_new", or the error code.
export async function addReadingData(
  text,
  { say, inApp = false, surface = "", storage = globalThis.localStorage, reload = () => globalThis.location.reload() } = {}
) {
  try {
    const result = await importTransfer(text, storage);
    capture("reader_transfer_imported", { ...result.counts, changed: result.changed, surface });
    say(importMessage(result), false);
    if (!result.changed) return "nothing_new";
    setTimeout(reload, RELOAD_DELAY_MS);
    return "imported";
  } catch (error) {
    const code = error?.message || "damaged";
    capture("reader_transfer_import_failed", { reason: code, surface });
    // An empty clipboard is the common case and gets directions, not an error.
    say(errorText(code, inApp), code !== "not_a_code");
    return code;
  }
}

// The Paste card: the iPhone Home Screen app, before it holds any reading data,
// until the reader taps Not now.
export function offersPasteCard({ standalone, store, dismissed }) {
  return standalone === true && !dismissed && !hasReadingData(store);
}

// ---------------------------------------------------------------------- UI
function element(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

const button = (label, className = "") => {
  const el = element("button", className, label);
  el.type = "button";
  return el;
};

function checkGlyph() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [name, value] of Object.entries({
    viewBox: "0 0 24 24",
    width: "18",
    height: "18",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "2.5",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    "aria-hidden": "true",
  })) {
    svg.setAttribute(name, value);
  }
  svg.classList.add("site-transfer-check");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M5 12.5l4.5 4.5L19 7.5");
  svg.append(path);
  return svg;
}

const statusLine = (text, isError = false) => {
  const line = element("p", `site-transfer-status${isError ? " is-error" : ""}`, text);
  line.setAttribute("role", "status");
  return line;
};

const doneLine = (text) => {
  const line = element("p", "site-transfer-done");
  line.setAttribute("role", "status");
  line.append(checkGlyph(), element("span", "", text));
  return line;
};

let boxIds = 0;
function labelledBox(labelText) {
  const box = element("textarea");
  box.id = `site-transfer-box-${++boxIds}`;
  box.rows = 3;
  box.spellcheck = false;
  box.autocapitalize = "off";
  box.autocomplete = "off";
  const label = element("label", "", labelText);
  label.htmlFor = box.id;
  return { label, box };
}

// copy is { code, copied } from window.aiFeedTransfer.copy(), started inside
// the tap. Shows the outcome in slot. On failure, offer one more tap (retry),
// else the text to copy by hand.
export async function showCopyResult(slot, copy, { forApp = false, retry = false, surface = "" } = {}) {
  const store = readStore();
  const counts = countStore(store);
  const copied = await copy.copied;
  capture("reader_transfer_exported", { ...counts, keys: Object.keys(store).length, copied, surface });
  if (copied) {
    slot.replaceChildren(doneLine(copiedMessage(counts, { forApp })));
    return true;
  }
  if (retry) {
    const again = button(tr("transfer.copy", "Copy reading data"), "site-transfer-primary");
    again.addEventListener("click", () => {
      const next = globalThis.aiFeedTransfer?.copy();
      if (next) showCopyResult(slot, next, { forApp, surface });
    });
    slot.replaceChildren(statusLine(tr("transfer.copyFirst", "Copy your saved stories and Watchlist first, then paste them in the app.")), again);
    return false;
  }
  let code = "";
  try {
    code = await copy.code;
  } catch {}
  if (!code) {
    slot.replaceChildren(statusLine(tr("transfer.loadFailed", "Couldn't open this. Check your connection and try again."), true));
    return false;
  }
  const { label, box } = labelledBox(tr("transfer.copyByHand", "Your reading data"));
  box.readOnly = true;
  box.value = code;
  slot.replaceChildren(statusLine(tr("transfer.copyFailed", "This browser blocked copying. Select the text below and copy it."), true), label, box);
  box.focus();
  box.select();
  return false;
}

export function readClipboard() {
  try {
    return navigator.clipboard.readText();
  } catch (error) {
    return Promise.reject(error);
  }
}

// read is the clipboard read the tap started. Shows the outcome in slot; when
// the browser refuses to read the clipboard, offers a box to paste into.
// onOutcome hears every import's outcome, including one from that box.
export async function pasteInto(slot, read, { inApp = false, surface = "", onOutcome = () => {} } = {}) {
  const status = statusLine("");
  const say = (text, isError) => {
    status.textContent = text;
    status.classList.toggle("is-error", Boolean(isError));
  };
  const add = async (text) => {
    const outcome = await addReadingData(text, { say, inApp, surface });
    if (outcome === "imported") slot.replaceChildren(doneLine(status.textContent));
    onOutcome(outcome);
    return outcome;
  };
  slot.replaceChildren(status);
  let text;
  try {
    text = await read;
  } catch {
    const { label, box } = labelledBox(tr("transfer.pasteLabel", "Paste your reading data here"));
    const addButton = button(tr("transfer.import", "Add"), "site-transfer-primary");
    addButton.addEventListener("click", async () => {
      addButton.disabled = true;
      if ((await add(box.value)) !== "imported") addButton.disabled = false;
    });
    say(tr("transfer.pasteBlocked", "This browser would not let the page read the clipboard. Paste below, then tap Add."), true);
    slot.append(label, box, addButton);
    box.focus();
    onOutcome("blocked");
    return "blocked";
  }
  return add(text);
}

const dismissCard = () => {
  try {
    localStorage.setItem(CARD_DISMISSED_KEY, String(Date.now()));
  } catch {}
};

// Mounts the Paste card under the site header when offersPasteCard says so.
// Returns the card or null.
export function mountPasteCard() {
  let dismissed = true;
  try {
    dismissed = localStorage.getItem(CARD_DISMISSED_KEY) !== null;
  } catch {}
  if (!offersPasteCard({ standalone: navigator.standalone === true, store: readStore(), dismissed })) return null;
  if (document.querySelector(".site-transfer-card")) return null;
  const bar = document.querySelector(".site-chrome");
  if (!bar) return null;

  const card = element("section", "site-transfer-card");
  const title = element("h2", "", tr("transfer.cardTitle", "Bring your saved stories and Watchlist from Safari"));
  title.id = "site-transfer-card-title";
  card.setAttribute("aria-labelledby", title.id);
  const body = element("p", "site-transfer-card-body", tr("transfer.cardBody", "Tap Paste to add what you copied in Safari."));
  const actions = element("div", "site-transfer-actions");
  const paste = button(tr("transfer.paste", "Paste"), "site-transfer-primary");
  const later = button(tr("transfer.notNow", "Not now"), "site-transfer-quiet");
  actions.append(paste, later);
  const slot = element("div", "site-transfer-slot");
  card.append(title, body, actions, slot);

  const onOutcome = (outcome) => {
    if (outcome === "nothing_new") dismissCard();
    if (outcome === "imported") actions.hidden = true;
    else paste.disabled = false;
  };
  paste.addEventListener("click", () => {
    const read = readClipboard();
    paste.disabled = true;
    pasteInto(slot, read, { inApp: true, surface: "card", onOutcome });
  });
  later.addEventListener("click", () => {
    dismissCard();
    capture("reader_transfer_card_dismissed", {});
    card.remove();
  });

  bar.after(card);
  capture("reader_transfer_card_shown", {});
  return card;
}

