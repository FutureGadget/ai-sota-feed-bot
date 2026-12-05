// The iPhone "Add to Home Screen" sheet.
//
// iOS has no install API, so this says where to tap, with a drawing of each
// button. Lazy-loaded by web/site-chrome.js (window.aiFeedInstall.start) when
// the install state is "ios". When the tap also copied the reader's saved
// stories (the Home Screen app starts with empty storage), the sheet's first
// line says so. Spec: docs/product-specs/home-screen-install.md.

const tr = (key, fallback, vars) => {
  // t() answers a key it lacks with the key. An older copy of the page lacks
  // the keys added since it was built, so the English text stands in.
  const found = typeof globalThis.t === "function" ? globalThis.t(key) : key;
  const text = found === key ? fallback : found;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

// Same URL (and ?v=) site-chrome.js imports, so it is one module instance.
const transfer = () => import(`/reader-transfer.js${new URL(import.meta.url).search}`);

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

// copy is what window.aiFeedTransfer.copy() returned inside the install tap,
// or null when there was nothing to move.
export function openInstallSheet({ browser = "safari", version = safariVersion(navigator.userAgent), copy = null } = {}) {
  const existing = document.querySelector("dialog.site-install-dialog");
  if (existing?.open) return existing;
  existing?.remove();

  const dialog = el("dialog", "site-dialog site-install-dialog");
  const panel = el("div", "site-dialog-panel");
  const head = el("div", "site-dialog-head");
  const heading = el("h2", "", tr("install.title", "Put LLM Digest on your Home Screen"));
  heading.id = "site-dialog-site-install-dialog";
  dialog.setAttribute("aria-labelledby", heading.id);
  const close = el("button", "site-dialog-close", tr("common.close", "Close"));
  close.type = "button";
  head.append(heading, close);

  const body = el("div", "site-install");
  const list = el("ol", "site-install-steps");
  panel.append(head, body);
  if (copy) {
    const slot = el("div", "site-transfer-slot site-install-copy");
    body.append(slot);
    transfer().then(
      (mod) => mod.showCopyResult(slot, copy, { forApp: true, retry: true, surface: "install" }),
      () => slot.remove()
    );
  }
  body.append(list);
  dialog.append(panel);
  document.body.append(dialog);

  for (const step of sheetSteps({ browser, version })) {
    const item = el("li");
    item.dataset.step = step.id;
    const text = el("span");
    text.append(...withGlyphs(tr(step.key, step.fallback)));
    item.append(text);
    list.append(item);
  }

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
  close.focus();
  return dialog;
}
