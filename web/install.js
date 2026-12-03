// The iPhone "Add to Home Screen" sheet.
//
// iOS has no install API, so this says where to tap. Lazy-loaded by
// web/site-chrome.js (window.aiFeedInstall.start) when the install state is
// "ios". When this browser holds saved stories it first offers to copy them,
// because the Home Screen app starts with empty storage; the copy is encoded
// when the sheet opens so the tap can write the clipboard (Safari refuses a
// write that follows an await). Spec: docs/product-specs/home-screen-install.md.

const tr = (key, fallback, vars) => {
  const text = typeof globalThis.t === "function" ? globalThis.t(key) : fallback;
  return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
};

// Same URL (and ?v=) site-chrome.js imported, so it is one module instance.
const transfer = () => import(`/reader-transfer.js${new URL(import.meta.url).search}`);

// The steps, in order, for a browser ("safari" or "chromium") and whether this
// browser holds reading data worth copying first.
export function sheetSteps({ browser = "safari", hasData = false } = {}) {
  return [
    ...(hasData ? [{ id: "copy", key: "install.stepCopy" }] : []),
    { id: "share", key: browser === "chromium" ? "install.stepShareChromium" : "install.stepShareSafari" },
    { id: "add", key: "install.stepAdd" },
  ];
}

const FALLBACK = {
  "install.stepCopy": "Copy your saved stories first",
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

  const body = el("div", "site-transfer site-install");
  const list = el("ol", "site-install-steps");
  const status = el("p", "site-transfer-status");
  status.setAttribute("role", "status");
  panel.append(head, body);
  body.append(list, status);
  dialog.append(panel);
  document.body.append(dialog);

  let store = {};
  let isFresh = true;
  let code = "";
  let copyButton = null;
  let manualBox = null;

  const render = () => {
    list.replaceChildren();
    for (const step of sheetSteps({ browser, hasData: !isFresh })) {
      const item = el("li");
      const text = el("span", "", tr(step.key, FALLBACK[step.key]));
      if (step.id === "share") text.prepend(shareGlyph(), " ");
      item.append(text);
      if (step.id === "copy") {
        copyButton = el("button", "site-transfer-primary", tr("transfer.copy", "Copy reading data"));
        copyButton.type = "button";
        copyButton.disabled = !code;
        manualBox = el("textarea");
        manualBox.readOnly = true;
        manualBox.rows = 3;
        manualBox.hidden = true;
        manualBox.setAttribute("aria-label", tr("transfer.copyByHand", "Copy it by hand"));
        copyButton.addEventListener("click", onCopy);
        item.append(copyButton, manualBox);
      }
      list.append(item);
    }
  };

  const onCopy = () => {
    const done = () => {
      status.textContent = tr("install.copied", "Copied. Paste it in the app after you open it.");
      status.classList.remove("is-error");
    };
    const byHand = () => {
      manualBox.value = code;
      manualBox.hidden = false;
      manualBox.focus();
      manualBox.select();
      status.textContent = tr("transfer.copyFailed", "This browser blocked copying. Select the code and copy it by hand.");
      status.classList.add("is-error");
    };
    if (!navigator.clipboard?.writeText) return byHand();
    navigator.clipboard.writeText(code).then(done, byHand);
  };

  render();
  // Encode now, not on tap: the tap must write the clipboard synchronously.
  transfer().then(async (mod) => {
    store = mod.readStore();
    // Flags like a retired nudge make a store non-fresh; offer the copy only
    // when there are saved stories, follows or watches to carry.
    const counts = mod.countStore(store);
    isFresh = !(counts.saved || counts.follows || counts.watch);
    if (!isFresh) {
      try {
        code = await mod.encodeTransfer(store);
      } catch {
        code = "";
      }
    }
    if (dialog.isConnected) render();
  }, () => {});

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
