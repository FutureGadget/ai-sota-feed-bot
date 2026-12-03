// Move reading data between browsers, and into the iPhone Home Screen app.
//
// iOS gives a Home Screen web app its own empty storage, so saved stories, the
// Watchlist, follows and the reader id stay in Safari. This module turns the
// localStorage keys that hold a reader's own choices into one pasteable code
// and merges such a code into another browser's storage.
//
// Lazy-loaded: web/site-chrome.js imports it on the first tap of "Move reading
// data" and, in the iPhone app, once at first launch. Pure functions are
// exported for tests/test_reader_transfer.mjs; the dialog runs only when
// openTransferDialog() is called. Spec: docs/product-specs/reader-data-transfer.md.

// UI text comes from the page's dictionary (global t(), written by
// pipeline/render_home.py) where the page has one. tests/test_ui_dictionary.py
// pins every English fallback to config/ui/en.json.
const tr = (key, fallback, vars) => {
  const text = typeof globalThis.t === "function" ? globalThis.t(key) : fallback;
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
  ai_feed_watch_intro_dismissed_v1: { kind: "flag" },
  ai_feed_last_visit_at: { kind: "latest" }, // ms
  ai_feed_anon_user_id: { kind: "identity" },
  theme: { kind: "keep", allow: ["light", "dark"], startup: true }, // the page writes its default on load
  weekly_view_mode: { kind: "keep", allow: ["scan", "detailed"] },
};

// Keys that are read or written but never move, with the reason.
export const NOT_TRANSFERRED = {
  ai_feed_visit_session_at: "session marker",
  ai_feed_catchup_open: "UI open state",
  ai_feed_catchup_dismissed: "per-visit dismissal",
  ai_feed_pool_open: "UI open state",
  ai_feed_tuning_banner_dismissed: "per-browser banner",
  ai_feed_whats_new_dismissed_v1: "per-browser banner",
  ai_feed_whats_new_expanded_v1: "UI open state",
  ai_feed_editor_desk_dismissed_v1: "per-visit dismissal (sessionStorage, key prefix)",
  ai_feed_skill_lab_promo_seen_v1: "per-item promo flag (key prefix)",
  ai_feed_transfer_prompt_done_v1: "this feature's own prompt",
  ai_feed_visit_days_v1: "per-browser visit record; the Home Screen app starts its own",
  ai_feed_install_card_dismissed_v1: "per-browser dismissal of the install card",
  ai_feed_install_launched_v1: "per-install first-launch marker",
};

export const PROMPT_DONE_KEY = "ai_feed_transfer_prompt_done_v1";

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
// the last-visit time and keys the pages write on load do not count.
export function isFreshStore(store) {
  return !Object.entries(TRANSFER_KEYS).some(
    ([key, spec]) => isSet(store[key]) && spec.kind !== "identity" && spec.kind !== "latest" && !spec.startup
  );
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

// ---------------------------------------------------------------------- UI
const capture = (event, props) => {
  try {
    globalThis.aiFeedPostHog?.capture?.(event, props);
  } catch {}
};

const errorText = (code) => {
  switch (code) {
    case "not_a_code":
      return tr("transfer.errorNotACode", "That is not reading data. Copy it again from the other browser.");
    case "too_large":
      return tr("transfer.errorTooLarge", "That code is too large to add.");
    case "newer_version":
      return tr("transfer.errorNewer", "That code comes from a newer version of the site. Reload this page and try again.");
    case "storage":
      return tr("transfer.errorStorage", "This browser would not save the data. Check that it allows site storage.");
    default:
      return tr("transfer.errorDamaged", "That code looks damaged or cut off. Copy it again.");
  }
};

const markPromptDone = () => {
  try {
    localStorage.setItem(PROMPT_DONE_KEY, "1");
  } catch {}
};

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

// Same markup as the site's other dialogs (createDialog in site-chrome.js), so
// site-chrome.css styles it.
export function openTransferDialog({ mode = "export" } = {}) {
  const existing = document.querySelector("dialog.site-transfer-dialog");
  if (existing?.open) return existing;
  existing?.remove();

  const dialog = element("dialog", "site-dialog site-transfer-dialog");
  const panel = element("div", "site-dialog-panel");
  const head = element("div", "site-dialog-head");
  const heading = element("h2", "", tr("transfer.title", "Move reading data"));
  heading.id = "site-dialog-site-transfer-dialog";
  dialog.setAttribute("aria-labelledby", heading.id);
  const close = button(tr("common.close", "Close"), "site-dialog-close");
  head.append(heading, close);

  const body = element("div", "site-transfer");
  const intro = element(
    "p",
    "",
    tr(
      "transfer.intro",
      "Your saved stories, Watchlist and follows live in this browser only. Copy them here, then paste them in another browser or in the Home Screen app."
    )
  );
  const copy = button(tr("transfer.copy", "Copy reading data"), "site-transfer-primary");
  copy.disabled = true;
  const manual = element("div", "site-transfer-manual");
  manual.hidden = true;
  const manualLabel = element("label", "", tr("transfer.copyByHand", "Copy it by hand"));
  const manualBox = element("textarea");
  manualBox.readOnly = true;
  manualBox.rows = 4;
  manualBox.id = "site-transfer-out";
  manualLabel.htmlFor = manualBox.id;
  manual.append(manualLabel, manualBox);

  const pasteLabel = element("label", "", tr("transfer.pasteLabel", "Paste reading data from another browser"));
  const input = element("textarea");
  input.id = "site-transfer-in";
  input.rows = 4;
  input.spellcheck = false;
  input.autocapitalize = "off";
  input.autocomplete = "off";
  pasteLabel.htmlFor = input.id;
  const row = element("div", "site-transfer-row");
  const paste = button(tr("transfer.paste", "Paste"));
  paste.hidden = !navigator.clipboard?.readText;
  const add = button(tr("transfer.import", "Add to this browser"), "site-transfer-primary");
  row.append(paste, add);
  const status = element("p", "site-transfer-status");
  status.setAttribute("role", "status");
  body.append(intro, copy, manual, pasteLabel, input, row, status);
  panel.append(head, body);
  dialog.append(panel);
  document.body.append(dialog);

  const say = (text, isError = false) => {
    status.textContent = text;
    status.classList.toggle("is-error", isError);
  };

  // Encode on open, so the Copy tap writes the clipboard in the same gesture.
  // Safari refuses a clipboard write that follows an await.
  const store = readStore();
  const codePromise = isFreshStore(store) ? Promise.resolve("") : encodeTransfer(store);
  let code = "";
  codePromise.then(
    (value) => {
      code = value;
      copy.disabled = false;
    },
    () => {
      copy.disabled = false;
    }
  );

  copy.addEventListener("click", () => {
    if (!code) {
      say(tr("transfer.empty", "There is nothing to copy yet. Save a story or follow a topic first."), true);
      return;
    }
    const counts = countStore(store);
    const done = () => {
      say(tr("transfer.copied", "Copied. Paste it in the other browser or app."));
      capture("reader_transfer_exported", { ...counts, keys: Object.keys(store).length, copied: true });
    };
    const byHand = () => {
      manualBox.value = code;
      manual.hidden = false;
      manualBox.focus();
      manualBox.select();
      say(tr("transfer.copyFailed", "This browser blocked copying. Select the code and copy it by hand."), true);
      capture("reader_transfer_exported", { ...counts, keys: Object.keys(store).length, copied: false });
    };
    if (!navigator.clipboard?.writeText) return byHand();
    navigator.clipboard.writeText(code).then(done, byHand);
  });

  paste.addEventListener("click", async () => {
    try {
      input.value = await navigator.clipboard.readText();
      say("");
      input.focus();
    } catch {
      say(tr("transfer.pasteBlocked", "This browser would not let the page read the clipboard. Paste into the box instead."), true);
      input.focus();
    }
  });

  add.addEventListener("click", async () => {
    if (!input.value.trim()) {
      say(tr("transfer.pasteFirst", "Paste the code first."), true);
      input.focus();
      return;
    }
    add.disabled = true;
    try {
      const { counts, changed } = await importTransfer(input.value);
      markPromptDone();
      capture("reader_transfer_imported", { ...counts, changed });
      if (!changed) {
        say(tr("transfer.nothingNew", "Nothing new to add. This browser already has that data."));
        add.disabled = false;
        return;
      }
      say(
        tr("transfer.imported", "Added. Saved stories {saved}, watched topics {watch}, followed storylines {follows}. Reloading.", counts)
      );
      // Pages read storage once at start-up.
      setTimeout(() => location.reload(), 1200);
    } catch (error) {
      say(errorText(error?.message), true);
      add.disabled = false;
    }
  });

  const root = document.documentElement;
  const shut = () => {
    if (dialog.open) dialog.close();
  };
  close.addEventListener("click", shut);
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) shut();
  });
  dialog.addEventListener("close", () => {
    root.classList.remove("site-dialog-open");
    dialog.remove();
  });
  dialog.showModal();
  root.classList.add("site-dialog-open");
  (mode === "import" ? input : close).focus();
  return dialog;
}

// iPhone Home Screen app, first launch: the app's storage is empty, Safari's
// is not. Shown once, only when site-chrome.js found the app and no earlier choice.
export function showFirstLaunchNotice() {
  if (!isFreshStore(readStore())) return null;
  const anchor = document.querySelector(".site-chrome");
  if (!anchor || document.querySelector(".site-transfer-notice")) return null;
  const notice = element("aside", "site-transfer-notice");
  notice.setAttribute("aria-label", tr("transfer.title", "Move reading data"));
  const text = element(
    "p",
    "",
    tr("transfer.notice", "Copied your saved stories in Safari? Tap Paste. Otherwise copy them from Safari's Editor's Desk first.")
  );
  const paste = button(tr("transfer.paste", "Paste"), "site-transfer-primary");
  const close = button(tr("common.close", "Close"));
  const dismiss = () => {
    markPromptDone();
    notice.remove();
  };
  paste.addEventListener("click", () => {
    dismiss();
    openTransferDialog({ mode: "import" });
  });
  close.addEventListener("click", dismiss);
  notice.append(text, paste, close);
  anchor.after(notice);
  return notice;
}
