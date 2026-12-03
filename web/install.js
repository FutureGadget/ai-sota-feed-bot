// The iPhone "Add to Home Screen" sheet.
//
// iOS has no install API, so this says where to tap. Lazy-loaded by
// web/site-chrome.js (window.aiFeedInstall.start) when the install state is
// "ios". Spec: docs/product-specs/home-screen-install.md.

const tr = (key, fallback, vars) => {
  const text = typeof globalThis.t === "function" ? globalThis.t(key) : fallback;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

// The steps, in order, for a browser ("safari" or "chromium").
export function sheetSteps({ browser = "safari" } = {}) {
  return [
    { id: "share", key: browser === "chromium" ? "install.stepShareChromium" : "install.stepShareSafari" },
    { id: "add", key: "install.stepAdd" },
  ];
}

const FALLBACK = {
  "install.stepShareChromium": "Tap Share in the address bar",
  "install.stepShareSafari": "Tap Share (in the compact tab bar, tap ••• first)",
  "install.stepAdd": "Tap Add to Home Screen, keep Open as Web App on, then tap Add.",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

// A square with an up arrow, like the iOS share glyph.
function shareGlyph() {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "18");
  svg.setAttribute("height", "18");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", tr("install.shareGlyph", "Share"));
  svg.classList.add("site-install-glyph");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", "M12 15V3M8 7l4-4 4 4M7 11H5v10h14V11h-2");
  svg.append(path);
  return svg;
}

export function openInstallSheet({ browser = "safari" } = {}) {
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
  body.append(list);
  dialog.append(panel);
  document.body.append(dialog);

  for (const step of sheetSteps({ browser })) {
    const item = el("li");
    const text = el("span", "", tr(step.key, FALLBACK[step.key]));
    if (step.id === "share") text.prepend(shareGlyph(), " ");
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
