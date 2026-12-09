// The iPhone "Add to Home Screen" sheet.
//
// iOS has no install API, so this says where to tap, with a drawing of each
// button, under a drawing of what the app adds (a Home Screen icon and, where
// push is configured, a notification). Lazy-loaded by web/site-chrome.js
// (window.aiFeedInstall.start) when the install state is "ios". When the tap
// also copied the reader's saved stories (the Home Screen app starts with empty
// storage), a line above the steps says so.
// Spec: docs/product-specs/home-screen-install.md.

const tr = (key, fallback, vars) => {
  // t() answers a key it lacks with the key. An older copy of the page lacks
  // the keys added since it was built, so the English text stands in.
  const found = typeof globalThis.t === "function" ? globalThis.t(key) : key;
  const text = found === key ? fallback : found;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

// Same URLs (and ?v=) site-chrome.js imports, so each is one module instance.
const transfer = () => import(`/reader-transfer.js${new URL(import.meta.url).search}`);
const push = () => import(`/push.js${new URL(import.meta.url).search}`);

// Safari's major version from its Version/NN token. iOS 26 froze the OS version
// in the user agent, so the iPhone OS token cannot tell 26 from 27.
export function safariVersion(userAgent = "") {
  const match = /\bVersion\/(\d+)/.exec(userAgent);
  return match ? Number(match[1]) : 0;
}

// Each step's text names its buttons as {glyph} placeholders, drawn inline.
// fallback is the English text, for pages without a dictionary.
const STEP = {
  menu: { key: "install.stepMenu", fallback: "Tap {menu} on the left of the address bar. If the bar has shrunk, tap the address first." },
  shareViewMore: { key: "install.stepShareViewMore", fallback: "Tap {share} Share, then {viewMore} View More." },
  addWebApp: { key: "install.stepAddWebApp", fallback: "Tap {add} Add to Home Screen, keep Open as Web App on, then tap Add." },
  shareCompact: { key: "install.stepShareCompact", fallback: "Tap {share} Share. If you only see {more} next to the address, tap it first." },
  viewMoreAdd: { key: "install.stepViewMoreAdd", fallback: "Tap {viewMore} View More, then {add} Add to Home Screen. Keep Open as Web App on and tap Add." },
  shareSafari: { key: "install.stepShareSafari", fallback: "Tap {share} Share." },
  add: { key: "install.stepAdd", fallback: "Tap {add} Add to Home Screen, then tap Add." },
  shareChromium: { key: "install.stepShareChromium", fallback: "Tap {share} Share in the address bar." },
};

// The steps, in order, for a browser ("safari" or "chromium") and Safari's
// major version. Safari 27 moved Share into the menu left of the address bar;
// 26 added View More; older Safari shows Share in the toolbar.
export function sheetSteps({ browser = "safari", version = 0 } = {}) {
  const ids =
    browser === "chromium"
      ? ["shareChromium", "addWebApp"]
      : version >= 27
        ? ["menu", "shareViewMore", "addWebApp"]
        : version === 26
          ? ["shareCompact", "viewMoreAdd"]
          : ["shareSafari", "add"];
  return ids.map((id) => ({ id, ...STEP[id] }));
}

// The preview's text: a sample notification under the title the sender uses
// (pipeline/push_notify.py), and the caption that says what each half means.
export const PREVIEW = {
  noteTitle: { key: "push.noteFront", fallback: "New on the front page" },
  headline: { key: "install.previewHeadline", fallback: "New model release changes API pricing and rate limits" },
  now: { key: "install.previewNow", fallback: "now" },
  app: { key: "install.previewApp", fallback: "Opens from your Home Screen in one tap." },
  push: { key: "install.previewPush", fallback: "Turn on notifications in the app to hear when a story reaches the front page." },
};
const previewText = (id) => tr(PREVIEW[id].key, PREVIEW[id].fallback);

// iOS button drawings: what the reader looks for on screen.
const GLYPHS = {
  share: { d: "M12 15V3M8 7l4-4 4 4M7 11H5v10h14V11h-2" },
  menu: { d: "M4 7h16M4 12h16M4 17h16" },
  more: { dots: true },
  viewMore: { d: "M8.5 10.5l3.5 3.5 3.5-3.5", circle: true },
  add: { d: "M12 8.5v7M8.5 12h7", square: true },
};

function glyph(name) {
  const spec = GLYPHS[name];
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [attr, value] of Object.entries({
    viewBox: "0 0 24 24",
    width: "20",
    height: "20",
    fill: "none",
    stroke: "currentColor",
    "stroke-width": "2",
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
  })) {
    svg.setAttribute(attr, value);
  }
  // The step text names Share, View More and Add to Home Screen beside their
  // drawing; only the two bare buttons need a spoken name.
  const label = name === "menu" ? tr("install.glyphMenu", "Menu button") : name === "more" ? tr("install.glyphMore", "More button") : "";
  if (label) {
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", label);
  } else {
    svg.setAttribute("aria-hidden", "true");
  }
  svg.classList.add("site-install-glyph");
  const shape = (tag, attrs) => {
    const node = document.createElementNS(ns, tag);
    for (const [attr, value] of Object.entries(attrs)) node.setAttribute(attr, value);
    svg.append(node);
  };
  if (spec.circle) shape("circle", { cx: "12", cy: "12", r: "9" });
  if (spec.square) shape("rect", { x: "4", y: "4", width: "16", height: "16", rx: "4" });
  if (spec.dots) for (const cx of ["5", "12", "19"]) shape("circle", { cx, cy: "12", r: "1.6", fill: "currentColor", stroke: "none" });
  if (spec.d) shape("path", { d: spec.d });
  return svg;
}

// Text with {glyph} placeholders, as nodes. An unknown placeholder stays text.
function withGlyphs(text) {
  const nodes = [];
  for (const [i, part] of text.split(/\{(\w+)\}/).entries()) {
    if (i % 2 && GLYPHS[part]) nodes.push(glyph(part));
    else if (part) nodes.push(i % 2 ? `{${part}}` : part);
  }
  return nodes;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// The app icon as iOS shows it: web/favicon.svg's geometry and its own
// colours, which do not follow the page theme.
function appMark(className) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 512 512");
  svg.setAttribute("class", className);
  for (const [tag, attrs] of [
    ["rect", { width: "512", height: "512", rx: "128", fill: "#d0262d" }],
    ["rect", { x: "128", y: "154", width: "256", height: "41", rx: "20", fill: "#fff" }],
    ["rect", { x: "128", y: "236", width: "256", height: "41", rx: "20", fill: "#fff" }],
    ["rect", { x: "128", y: "318", width: "154", height: "41", rx: "20", fill: "#fff" }],
  ]) {
    const node = document.createElementNS(ns, tag);
    for (const [attr, value] of Object.entries(attrs)) node.setAttribute(attr, value);
    svg.append(node);
  }
  return svg;
}

// A drawn Home Screen with a notification banner at its top: what the app
// adds. Generic and personal-data free. data-push is "pending" (the banner and
// its caption line hold their space, unseen), then "on" where push is
// configured, or "off", which gives the space back.
function preview() {
  const figure = el("figure", "site-install-preview");
  figure.dataset.push = "pending";
  const screen = el("div", "site-install-screen");
  screen.setAttribute("aria-hidden", "true");

  const note = el("div", "site-install-note");
  const noteText = el("div", "site-install-note-text");
  const noteHead = el("div", "site-install-note-head");
  noteHead.append(el("strong", "", previewText("noteTitle")), el("span", "site-install-note-time", previewText("now")));
  noteText.append(noteHead, el("p", "site-install-note-body", previewText("headline")));
  note.append(appMark("site-install-note-icon"), noteText);

  const apps = el("div", "site-install-apps");
  for (let i = 0; i < 4; i++) {
    const app = el("div", "site-install-app");
    if (i === 2) app.append(appMark("site-install-app-icon"), el("span", "site-install-app-label", "LLM Digest"));
    else app.append(el("span", "site-install-app-icon"), el("span", "site-install-app-bar"));
    apps.append(app);
  }
  screen.append(note, apps);

  const caption = el("figcaption");
  caption.append(el("span", "site-install-caption-app", previewText("app")), el("span", "site-install-caption-push", previewText("push")));
  figure.append(screen, caption);

  push()
    .then((mod) => mod.vapidKey())
    .then(
      (key) => (figure.dataset.push = key ? "on" : "off"),
      () => (figure.dataset.push = "off")
    );
  return figure;
}

// copy is what window.aiFeedTransfer.copy() returned inside the install tap,
// or null when there was nothing to move.
export function openInstallSheet({ browser = "safari", version = safariVersion(navigator.userAgent), copy = null } = {}) {
  const existing = document.querySelector("dialog.site-install-dialog");
  if (existing?.open) return existing;
  existing?.remove();

  // A page loaded before a deploy runs the older site-chrome.js, which has no
  // shared sheet; the reload brings the one this file needs.
  if (typeof globalThis.aiFeedSheet !== "function") {
    location.reload();
    return null;
  }
  const sheet = globalThis.aiFeedSheet({ className: "site-install-dialog", title: tr("install.title", "Put LLM Digest on your Home Screen") });
  const { dialog, panel } = sheet;
  const body = el("div", "site-install");
  const list = el("ol", "site-install-steps");
  panel.append(body);
  body.append(preview());
  if (copy) {
    const slot = el("div", "site-transfer-slot site-install-copy");
    body.append(slot);
    transfer().then(
      (mod) => mod.showCopyResult(slot, copy, { forApp: true, retry: true, surface: "install" }),
      () => slot.remove()
    );
  }
  body.append(list);

  for (const step of sheetSteps({ browser, version })) {
    const item = el("li");
    item.dataset.step = step.id;
    const text = el("span");
    text.append(...withGlyphs(tr(step.key, step.fallback)));
    item.append(text);
    list.append(item);
  }

  dialog.addEventListener("close", () => dialog.remove());
  sheet.open();
  return dialog;
}
