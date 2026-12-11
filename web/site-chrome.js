(() => {
  "use strict";

  // UI text comes from the page's dictionary (the global t(), written by
  // pipeline/render_home.py) where the page has one. The English fallback serves
  // pages without it; tests/test_ui_dictionary.py pins every fallback to
  // config/ui/en.json.
  const tr = (key, fallback, vars) => {
    // t() answers a key it lacks with the key. An older copy of the page lacks
    // the keys added since it was built, so the English text stands in.
    const found = typeof globalThis.t === "function" ? globalThis.t(key) : key;
    const text = found === key ? fallback : found;
    return vars ? text.replace(/\{(\w+)\}/g, (match, name) => (name in vars ? vars[name] : match)) : text;
  };

  const root = document.documentElement;
  if (root.classList.contains("site-chrome-enhanced")) return;

  // ------------------------------------------------------------------ install
  // One owner of "can this reader put the site on the Home Screen". Every
  // surface (Editor's Desk, the home feed card, the iPhone sheet) reads
  // window.aiFeedInstall instead of detecting again.
  //
  //   installed  running as an installed app (display-mode standalone or
  //              fullscreen, or navigator.standalone)
  //   prompt     a beforeinstallprompt event is stashed (Chromium)
  //   ios        iPhone/iPad Safari, or Chrome/Edge on iOS: install is the
  //              Share sheet's Add to Home Screen, which a page cannot open
  //   none       everything else, including in-app browsers and Firefox on iOS
  const IN_APP_BROWSER = /KAKAOTALK|NAVER|FBAN|FBAV|Instagram|\bLine\/|\bGSA\/|LinkedInApp|Snapchat/i;
  const IOS_CHROMIUM = /CriOS|EdgiOS/;
  const INSTALL_CARD_MIN_DAYS = 3;
  const INSTALL_CARD_QUIET_MS = 90 * 24 * 60 * 60 * 1000;
  const INSTALL_CARD_MAX_WIDTH = 768;
  const VISIT_DAYS_KEY = "ai_feed_visit_days_v1";
  const VISIT_DAYS_KEPT = 5;
  const CARD_DISMISSED_KEY = "ai_feed_install_card_dismissed_v1";
  const LAUNCHED_KEY = "ai_feed_install_launched_v1";

  const detectInstallState = ({ userAgent = "", maxTouchPoints = 0, standalone = false, displayModeStandalone = false, hasPrompt = false } = {}) => {
    if (standalone === true || displayModeStandalone) return "installed";
    if (IN_APP_BROWSER.test(userAgent)) return "none";
    if (hasPrompt) return "prompt";
    // iPadOS asks for the desktop site and reports a Mac.
    const ios = /iPhone|iPad|iPod/.test(userAgent) || (/Macintosh/.test(userAgent) && maxTouchPoints > 1);
    if (!ios) return "none";
    // Safari names its version; Chrome and Edge name themselves. Firefox and
    // other WebKit shells do neither, and iOS gives them no Add to Home Screen.
    return IOS_CHROMIUM.test(userAgent) || (/Version\//.test(userAgent) && /Safari\//.test(userAgent)) ? "ios" : "none";
  };

  // The home feed card: only where install works, on a phone, for a reader who
  // has shown they stay, and not again for 90 days after "Not now".
  const installCardEligible = ({ state, coarse, width, visitDays = 0, hasSaves = false, hasWatch = false, dismissedAt = 0, now = Date.now() } = {}) =>
    (state === "prompt" || state === "ios") &&
    Boolean(coarse) &&
    width < INSTALL_CARD_MAX_WIDTH &&
    (visitDays >= INSTALL_CARD_MIN_DAYS || hasSaves || hasWatch) &&
    !(dismissedAt > 0 && now - dismissedAt < INSTALL_CARD_QUIET_MS);

  // The desktop bar's destination links (site-bar-nav): which of them fit on
  // one row. The first ones in order, and always the current page's, which
  // takes the place of the last ones when it is further down the order. Fewer
  // than three reads as a broken menu, so then none.
  const BAR_NAV_MIN_LINKS = 3;
  const barLinksToShow = ({ widths = [], gap = 0, available = 0, current = -1 } = {}) => {
    const pinned = current >= 0 && current < widths.length ? current : -1;
    const fits = (lead) => {
      const shown = pinned >= lead ? [...widths.slice(0, lead), widths[pinned]] : widths.slice(0, lead);
      return shown.reduce((sum, width) => sum + width, 0) + gap * Math.max(shown.length - 1, 0) <= available;
    };
    let lead = widths.length;
    while (lead > 0 && !fits(lead)) lead -= 1;
    const shown = Array.from({ length: lead }, (_, index) => index);
    if (pinned >= lead && fits(lead)) shown.push(pinned);
    return shown.length >= BAR_NAV_MIN_LINKS ? shown : [];
  };
  globalThis.aiFeedChrome = { barLinksToShow };

  const capture = (event, props) => {
    try {
      globalThis.aiFeedPostHog?.capture?.(event, props);
    } catch {}
  };
  const storedJson = (key) => {
    try {
      const value = JSON.parse(localStorage.getItem(key));
      return value && typeof value === "object" ? value : null;
    } catch {
      return null;
    }
  };
  // ------------------------------------------------------------ reading data
  // web/reader-transfer.js moves saved stories, the Watchlist and follows to
  // another browser or the iPhone Home Screen app. It loads lazily, but WebKit
  // refuses a clipboard call that starts after an await, so a tap starts the
  // call here and hands the promise to the module.
  const transferUrl = `/reader-transfer.js${document.currentScript?.src ? new URL(document.currentScript.src).search : ""}`;
  const loadTransfer = () => import(transferUrl);
  // TRANSFER_KEYS entries with a label; tests/test_reader_transfer.mjs keeps
  // the two lists equal.
  const READING_DATA_KEYS = ["ai_feed_saved_items_v1", "ai_feed_watchlist_v1", "ai_feed_storyline_follows_v1"];
  const hasReadingData = () => READING_DATA_KEYS.some((key) => Object.keys(storedJson(key) || {}).length > 0);
  // The clipboard item holds a promise of the code, so the write starts in the
  // tap and ends once the module has encoded it. The writeText fallback, where
  // ClipboardItem is missing, can only start after the encode.
  const copyReadingData = () => {
    const code = loadTransfer().then((transfer) => transfer.encodeTransfer(transfer.readStore()));
    const blob = code.then((text) => new Blob([text], { type: "text/plain" }));
    // A failure surfaces through copied; these only keep it off the console.
    code.catch(() => {});
    blob.catch(() => {});
    let written;
    try {
      written =
        typeof ClipboardItem === "function" && navigator.clipboard?.write
          ? navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })])
          : code.then((text) => navigator.clipboard.writeText(text));
    } catch (error) {
      written = Promise.reject(error);
    }
    return { code, copied: written.then(() => true, () => false) };
  };
  const readClipboard = () => {
    try {
      return navigator.clipboard.readText();
    } catch (error) {
      return Promise.reject(error);
    }
  };
  globalThis.aiFeedTransfer = { hasData: hasReadingData, copy: copyReadingData };

  const localDay = (ms) => {
    const day = new Date(ms);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
  };
  const visitDays = () => {
    const days = storedJson(VISIT_DAYS_KEY);
    return Array.isArray(days) ? days.filter((day) => typeof day === "string") : [];
  };
  try {
    const today = localDay(Date.now());
    const days = visitDays();
    if (!days.includes(today)) localStorage.setItem(VISIT_DAYS_KEY, JSON.stringify([...days, today].slice(-VISIT_DAYS_KEPT)));
  } catch {}

  const installListeners = new Set();
  const installShown = new Set();
  let installPrompt = null;
  let justInstalled = false;
  const installInputs = () => ({
    userAgent: navigator.userAgent || "",
    maxTouchPoints: navigator.maxTouchPoints || 0,
    standalone: navigator.standalone === true,
    displayModeStandalone:
      justInstalled || ["standalone", "fullscreen"].some((mode) => Boolean(globalThis.matchMedia?.(`(display-mode: ${mode})`)?.matches)),
    hasPrompt: installPrompt !== null,
  });
  let installState = detectInstallState(installInputs());
  const refreshInstallState = () => {
    const next = detectInstallState(installInputs());
    if (next === installState) return;
    installState = next;
    installListeners.forEach((listener) => {
      try {
        listener(next);
      } catch {}
    });
  };

  const installUrl = `/install.js${document.currentScript?.src ? new URL(document.currentScript.src).search : ""}`;
  // beforeInstall runs once the tap has done its part: after the browser's own
  // dialog is asked for, or after the sheet's module loaded, so a caller can
  // close its own dialog without losing the tap or hiding a load failure.
  const startInstall = (surface, beforeInstall) => {
    const state = installState;
    capture("install_cta_clicked", { surface, state });
    if (state === "prompt" && installPrompt) {
      const event = installPrompt;
      // prompt() has to run inside the tap, and the event works once.
      let asked;
      try {
        asked = Promise.resolve(event.prompt());
      } catch (error) {
        asked = Promise.reject(error);
      }
      installPrompt = null;
      refreshInstallState();
      beforeInstall?.();
      return Promise.all([asked, event.userChoice]).then(
        ([, choice]) => {
          const outcome = choice?.outcome || "unknown";
          capture("install_prompt_result", { surface, outcome });
          if (surface === "card" && outcome === "dismissed") globalThis.aiFeedInstall?.dismissCard?.();
        },
        () => {}
      );
    }
    if (state === "ios") {
      // The Home Screen app starts with empty storage, so the same tap copies
      // what the reader would miss there.
      const copy = hasReadingData() ? copyReadingData() : null;
      const browser = IOS_CHROMIUM.test(navigator.userAgent || "") ? "chromium" : "safari";
      return import(installUrl).then(async (sheet) => {
        await beforeInstall?.();
        sheet.openInstallSheet({ browser, copy });
      });
    }
    return Promise.resolve();
  };

  globalThis.addEventListener?.("beforeinstallprompt", (event) => {
    event.preventDefault();
    installPrompt = event;
    refreshInstallState();
  });
  globalThis.addEventListener?.("appinstalled", () => {
    installPrompt = null;
    justInstalled = true;
    capture("app_installed", { surface: "browser" });
    refreshInstallState();
  });

  globalThis.aiFeedInstall = {
    state: () => installState,
    start: startInstall,
    onChange: (listener) => {
      installListeners.add(listener);
      return () => installListeners.delete(listener);
    },
    // Counts a CTA once per page and surface.
    shown: (surface) => {
      if (installShown.has(surface)) return;
      installShown.add(surface);
      capture("install_cta_shown", { surface, state: installState });
    },
    showCard: () => {
      try {
        return installCardEligible({
          state: installState,
          coarse: globalThis.matchMedia?.("(pointer: coarse)")?.matches,
          width: globalThis.innerWidth,
          visitDays: visitDays().length,
          hasSaves: Object.keys(storedJson("ai_feed_saved_items_v1") || {}).length > 0,
          hasWatch: Object.keys(storedJson("ai_feed_watchlist_v1") || {}).length > 0,
          dismissedAt: Number(localStorage.getItem(CARD_DISMISSED_KEY)) || 0,
          now: Date.now(),
        });
      } catch {
        return false;
      }
    },
    dismissCard: () => {
      try {
        localStorage.setItem(CARD_DISMISSED_KEY, String(Date.now()));
      } catch {}
    },
    detect: detectInstallState,
    cardEligible: installCardEligible,
  };

  // iOS sets navigator.standalone only in a Home Screen web app.
  const inApp = navigator.standalone === true;

  // The iPhone Home Screen app starts with empty storage: offer to paste what
  // the reader copied in Safari until this app holds reading data of its own.
  let pasteOffered = false;
  try {
    pasteOffered = inApp && !hasReadingData() && localStorage.getItem("ai_feed_transfer_card_dismissed_v1") === null;
  } catch {}
  if (pasteOffered) loadTransfer().then((transfer) => transfer.mountPasteCard(), () => {});

  // -------------------------------------------------------------------- push
  // web/push.js (lazy) owns notifications: the app card, the Desk section and
  // the subscription record. Here: where push can work, when to load it, and
  // counting a tapped push.
  //
  //   ready      this browser can subscribe (Chromium, Firefox, desktop
  //              Safari, the iPhone Home Screen app on iOS 16.4 and later)
  //   needs-app  an iPhone or iPad browser: iOS delivers push only to Home
  //              Screen apps, whatever the page can see
  //   none       everything else
  const detectPushSupport = ({ secure = false, hasWorker = false, hasPush = false, hasNotification = false, install = "none" } = {}) => {
    if (!secure) return "none";
    if (install === "ios") return "needs-app";
    return hasWorker && hasPush && hasNotification ? "ready" : "none";
  };
  // The installed app's card comes after the Paste card, never with it, and
  // only while the reader has not answered the permission prompt.
  const pushCardEligible = ({ support, install, permission, on = false, dismissed = false, pasteOffered: paste = false } = {}) =>
    support === "ready" && install === "installed" && permission === "default" && !on && !dismissed && !paste;
  const pushSupport = detectPushSupport({
    secure: globalThis.isSecureContext === true,
    hasWorker: "serviceWorker" in navigator,
    hasPush: "PushManager" in globalThis,
    hasNotification: "Notification" in globalThis,
    install: installState,
  });
  const pushModuleUrl = `/push.js${document.currentScript?.src ? new URL(document.currentScript.src).search : ""}`;
  const loadPush = () => import(pushModuleUrl);
  globalThis.aiFeedPush = { support: () => pushSupport, detect: detectPushSupport, cardEligible: pushCardEligible };
  try {
    // The home page rewrites its query string before this runs, so read the
    // URL the browser navigated to.
    const entry = performance.getEntriesByType?.("navigation")?.[0];
    if (new URL(entry ? entry.name : location.href).searchParams.get("from") === "push") {
      capture("push_open", {});
      const here = new URL(location.href);
      if (here.searchParams.has("from")) {
        here.searchParams.delete("from");
        history.replaceState(history.state, "", `${here.pathname}${here.search}${here.hash}`);
      }
    }
  } catch {}
  if (pushSupport === "ready") {
    try {
      const on = storedJson("ai_feed_push_v1")?.on === true;
      if (on) {
        const sync = () => setTimeout(() => loadPush().then((push) => push.keepInStep(), () => {}), 1);
        if (document.readyState === "complete") sync();
        else globalThis.addEventListener("load", sync, { once: true });
      } else if (
        pushCardEligible({
          support: pushSupport,
          install: installState,
          permission: globalThis.Notification.permission,
          dismissed: localStorage.getItem("ai_feed_push_card_dismissed_v1") !== null,
          pasteOffered,
        })
      ) {
        loadPush().then((push) => push.mountPushCard(), () => {});
      }
    } catch {}
  }

  // The installed app, first launch ever.
  try {
    if (installState === "installed" && localStorage.getItem(LAUNCHED_KEY) === null) {
      localStorage.setItem(LAUNCHED_KEY, "1");
      capture("standalone_first_launch", {});
    }
  } catch {}

  // ------------------------------------------------------------------- sheet
  // The one modal of the Editor's Desk and the iPhone install sheet
  // (web/install.js, through globalThis.aiFeedSheet). At phone width it is a
  // bottom sheet: it slides up, slides back down to close, and follows a finger
  // dragged down from its head, or from its content scrolled to the top.
  const phoneSheet = globalThis.matchMedia?.("(max-width: 640px)");
  const reducedMotion = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)");
  const CLOSE_ICON =
    '<svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true" focusable="false"><path d="M7 7l10 10M17 7L7 17"/></svg>';
  const createSheet = ({ className, title }) => {
    const dialog = document.createElement("dialog");
    dialog.className = `site-dialog ${className}`;
    const panel = document.createElement("div");
    panel.className = "site-dialog-panel";
    const head = document.createElement("div");
    head.className = "site-dialog-head";
    const grabber = document.createElement("span");
    grabber.className = "site-sheet-grabber";
    grabber.setAttribute("aria-hidden", "true");
    const heading = document.createElement("h2");
    heading.id = `site-dialog-${className}`;
    heading.tabIndex = -1;
    heading.textContent = title;
    dialog.setAttribute("aria-labelledby", heading.id);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "site-dialog-close";
    close.setAttribute("aria-label", tr("common.close", "Close"));
    close.innerHTML = CLOSE_ICON;
    head.append(grabber, heading, close);
    panel.append(head);
    dialog.append(panel);
    document.body.append(dialog);

    // The desk can be taller than the panel (latest updates plus every
    // destination). macOS hides overlay scrollbars, so without a hint the cut
    // menu reads as broken; fade the bottom edge while there is more to scroll.
    const syncScrollHint = () => {
      const scrollable = panel.scrollHeight > panel.clientHeight + 2;
      panel.classList.toggle("is-scrollable", scrollable);
      panel.classList.toggle("is-scrolled", panel.scrollTop > 0);
      panel.classList.toggle(
        "at-scroll-end",
        panel.scrollTop + panel.clientHeight >= panel.scrollHeight - 2
      );
    };
    panel.addEventListener("scroll", syncScrollHint, { passive: true });

    let scrollY = 0;
    let closing = null;
    let slide = null;
    let drag = null;
    const open = () => {
      scrollY = window.scrollY;
      dialog.showModal();
      root.classList.add("site-dialog-open");
      window.addEventListener("resize", syncScrollHint, { passive: true });
      // The title, not Close: WebKit rings a button focused after a tap.
      heading.focus({ preventScroll: true });
      requestAnimationFrame(syncScrollHint);
    };
    const shut = () => {
      if (!dialog.open) return Promise.resolve();
      closing ||= new Promise((resolve) => {
        dialog.addEventListener("close", resolve, { once: true });
        if (!phoneSheet?.matches || reducedMotion?.matches) {
          dialog.close();
          return;
        }
        // The backdrop's fade ends on the dialog too; wait for the sheet's.
        const onEnd = (event) => {
          if (event.animationName === "site-sheet-out") dialog.close();
        };
        slide = { onEnd, timer: setTimeout(() => dialog.close(), 400) };
        dialog.addEventListener("animationend", onEnd);
        dialog.classList.add("is-closing");
      });
      return closing;
    };
    close.addEventListener("click", shut);
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) shut();
    });
    dialog.addEventListener("cancel", (event) => {
      event.preventDefault();
      shut();
    });
    const settle = () => {
      drag = null;
      dialog.classList.remove("is-dragging");
      dialog.style.removeProperty("transform");
    };
    // Any close, including one the browser makes without the slide (a second
    // Escape), ends the slide, or its timer would close the sheet reopened.
    dialog.addEventListener("close", () => {
      if (slide) {
        clearTimeout(slide.timer);
        dialog.removeEventListener("animationend", slide.onEnd);
        slide = null;
      }
      closing = null;
      settle();
      dialog.classList.remove("is-closing");
      root.classList.remove("site-dialog-open");
      window.removeEventListener("resize", syncScrollHint);
      window.scrollTo(0, scrollY);
    });

    // Once WebKit scrolls for a touch, the page can no longer cancel its moves,
    // so a move down from the top is held from the start; the sheet follows only
    // past DRAG_SLOP, so a tap that drifts does not nudge it. Any move up is a
    // scroll. A second finger puts the sheet back.
    const DRAG_SLOP = 6;
    dialog.addEventListener(
      "touchstart",
      (event) => {
        if (drag?.moving) {
          settle();
          return;
        }
        drag = null;
        if (!phoneSheet?.matches || closing || event.touches.length !== 1) return;
        const fromHead = head.contains(event.target) && !close.contains(event.target);
        if (!fromHead && panel.scrollTop > 0) return;
        drag = { fromHead, startY: event.touches[0].clientY, lastY: 0, lastT: 0, speed: 0, offset: 0, moving: false };
      },
      { passive: true }
    );
    dialog.addEventListener(
      "touchmove",
      (event) => {
        if (!drag) return;
        const y = event.touches[0].clientY;
        if (!drag.moving) {
          const dy = y - drag.startY;
          if (!event.cancelable || dy < 0 || (!drag.fromHead && panel.scrollTop > 0)) {
            drag = null;
            return;
          }
          event.preventDefault();
          if (dy < DRAG_SLOP) return;
          Object.assign(drag, { moving: true, startY: y, lastY: y, lastT: event.timeStamp });
          dialog.classList.add("is-dragging");
          return;
        }
        event.preventDefault();
        drag.speed = (y - drag.lastY) / Math.max(1, event.timeStamp - drag.lastT);
        drag.lastY = y;
        drag.lastT = event.timeStamp;
        drag.offset = Math.max(0, y - drag.startY);
        dialog.style.transform = `translateY(${drag.offset}px)`;
      },
      { passive: false }
    );
    const release = () => {
      if (!drag?.moving) {
        drag = null;
        return;
      }
      const { offset, speed } = drag;
      dialog.classList.remove("is-dragging");
      drag = null;
      if (offset > dialog.offsetHeight / 4 || (offset > 32 && speed > 0.5)) shut();
      else dialog.style.removeProperty("transform");
    };
    dialog.addEventListener("touchend", release);
    dialog.addEventListener("touchcancel", release);

    return { dialog, panel, open, shut };
  };
  globalThis.aiFeedSheet = createSheet;

  const chrome = document.querySelector(".site-chrome");
  const nav = chrome?.querySelector(".site-nav-fallback");
  const actions = chrome?.querySelector(".site-actions-fallback");
  const browseButton = chrome?.querySelector("[data-site-browse-open]");
  const moreButton = chrome?.querySelector("[data-site-more-open]");
  const themeButton = actions?.querySelector("#themeToggle");
  const languageLinks = Array.from(actions?.querySelectorAll("[data-language-link]") || []);
  const preferredLanguageLinks = [];
  const preferredLanguages = (navigator.languages?.length ? navigator.languages : [navigator.language])
    .filter(Boolean)
    .map((lang) => String(lang).toLowerCase());
  const pageLocale = String(globalThis.UI?.locale || root.lang || "en").toLowerCase();
  const linkLocale = (link) => String(link.dataset.languageLocale || "").toLowerCase();
  // Whether a browser language asks for a page locale. "zh-tw" also matches
  // "zh-hant-tw": same language and region, with a script subtag between them.
  const prefersLocale = (locale, lang) => {
    const [base, region] = locale.split("-");
    const parts = lang.split("-");
    return lang === locale || lang.startsWith(`${locale}-`) || (Boolean(region) && parts[0] === base && parts.slice(1).includes(region));
  };

  // A link to another language shows when the browser prefers that language.
  // The link back to the default language (EN on a /ko/ page) always shows, so a
  // reader who landed on a translation can leave it whatever their browser says.
  if (languageLinks.length) {
    const defaultLocale = String(globalThis.UI?.defaultLocale || "en").toLowerCase();
    languageLinks.forEach((link) => {
      const locale = linkLocale(link);
      const matches = locale === defaultLocale || preferredLanguages.some((lang) => prefersLocale(locale, lang));
      link.hidden = !matches;
      if (matches && locale !== defaultLocale) preferredLanguageLinks.push(link);
    });
  }

  // ------------------------------------------------------- language suggestion
  // One line under the site bar offering this page in the reader's language:
  // the first browser language that this page exists in, unless that is the
  // page's own language. It never redirects. Keeping, accepting, or picking a
  // language in the globe menu is remembered, and it is not offered again.
  const LANGUAGE_CHOICE_KEY = "ai_feed_language_choice_v1";
  const languageChosen = () => {
    try {
      return localStorage.getItem(LANGUAGE_CHOICE_KEY) !== null;
    } catch {
      return true;
    }
  };
  const rememberLanguage = (locale) => {
    try {
      localStorage.setItem(LANGUAGE_CHOICE_KEY, locale);
    } catch {}
  };
  const suggestedLanguageLink = () => {
    for (const lang of preferredLanguages) {
      if (prefersLocale(pageLocale, lang)) return null;
      const link = languageLinks.find((candidate) => prefersLocale(linkLocale(candidate), lang));
      if (link) return link.dataset.languageOffer && link.dataset.languageRead ? link : null;
    }
    return null;
  };
  languageLinks.forEach((link) => link.addEventListener?.("click", () => rememberLanguage(linkLocale(link))));
  const suggested = languageLinks.length && chrome && !languageChosen() ? suggestedLanguageLink() : null;
  if (suggested) {
    const locale = linkLocale(suggested);
    const props = { suggested: locale, page_locale: pageLocale };
    const note = document.createElement("div");
    note.className = "site-language-suggest";
    note.lang = locale;
    note.setAttribute("role", "region");
    note.setAttribute("aria-label", suggested.dataset.languageOffer);
    const text = document.createElement("span");
    text.textContent = suggested.dataset.languageOffer;
    const accept = document.createElement("a");
    accept.href = suggested.getAttribute("href");
    accept.hreflang = locale;
    accept.textContent = suggested.dataset.languageRead;
    accept.addEventListener("click", () => {
      rememberLanguage(locale);
      capture("language_suggestion_accepted", props);
    });
    const keep = document.createElement("button");
    keep.type = "button";
    keep.lang = pageLocale;
    keep.textContent = tr("language.keep", "Keep English");
    keep.addEventListener("click", () => {
      rememberLanguage(pageLocale);
      capture("language_suggestion_kept", props);
      note.remove();
    });
    note.append(text, accept, keep);
    const siteBar = chrome.querySelector(".site-bar");
    if (siteBar) siteBar.after(note);
    else chrome.prepend(note);
    capture("language_suggestion_shown", props);
  }

  if (
    !chrome ||
    !nav ||
    !browseButton ||
    typeof HTMLDialogElement === "undefined"
  ) {
    // Not enhancing: show the fallback links site-chrome.css hides pre-boot.
    root.classList.add("site-chrome-static");
    return;
  }

  browseButton.setAttribute("aria-label", tr("chrome.deskOpen", "Open Editor's Desk"));
  const deskFull = document.createElement("span");
  deskFull.className = "site-desk-full";
  deskFull.textContent = tr("chrome.desk", "Editor's Desk");
  const deskShort = document.createElement("span");
  deskShort.className = "site-desk-short";
  deskShort.textContent = tr("chrome.deskShort", "Desk");
  browseButton.replaceChildren(deskFull, deskShort);
  if (moreButton) moreButton.hidden = true;
  if (themeButton) {
    themeButton.classList.add("site-theme-toggle");
    themeButton.setAttribute("title", themeButton.getAttribute("aria-label") || tr("chrome.themeToggle", "Toggle theme"));
    browseButton.before(themeButton);
  }
  const barLanguageMenu = languageLinks.length ? languageMenu(languageLinks, preferredLanguageLinks) : null;
  if (barLanguageMenu) browseButton.before(barLanguageMenu);

  // One menu with every language, in its own name: the browser's preferred
  // languages first, then the rest, with the page's language marked. Pages that
  // are not enhanced keep the single preferred-language link set above.
  function languageMenu(links, preferred) {
    const current = pageLocale;
    const nativeName = (code) => {
      try {
        const name = new Intl.DisplayNames([code], { type: "language" }).of(code);
        return name ? name.charAt(0).toLocaleUpperCase(code) + name.slice(1) : code.toUpperCase();
      } catch {
        return code.toUpperCase();
      }
    };
    const menu = document.createElement("details");
    menu.className = "site-language-menu site-bar-language-action";
    const summary = document.createElement("summary");
    summary.setAttribute("aria-label", `Language: ${nativeName(current)}`);
    const globe = document.createElement("span");
    globe.className = "ico ico-globe";
    globe.setAttribute("aria-hidden", "true");
    const codeLabel = document.createElement("span");
    codeLabel.className = "site-language-code";
    codeLabel.textContent = current.split("-")[0].toUpperCase();
    summary.append(globe, codeLabel);
    const list = document.createElement("div");
    list.className = "site-language-list";
    const here = document.createElement("span");
    here.className = "site-language-current";
    here.setAttribute("aria-current", "true");
    here.lang = current;
    here.textContent = nativeName(current);
    list.append(here);
    const rest = links.filter((link) => !preferred.includes(link));
    for (const link of [...preferred, ...rest]) {
      const code = String(link.dataset.languageLocale || "").toLowerCase();
      link.hidden = false;
      link.className = "site-language-option";
      link.lang = code;
      link.removeAttribute("title");
      link.setAttribute("aria-label", nativeName(code));
      link.textContent = nativeName(code);
      list.append(link);
    }
    menu.append(summary, list);
    // The list opens leftward from the button; on a phone where the button sits
    // near the left edge, open it rightward instead so it stays on screen.
    menu.addEventListener("toggle", () => {
      if (!menu.open) return;
      menu.classList.remove("site-language-menu-start");
      if (list.getBoundingClientRect().left < 8) menu.classList.add("site-language-menu-start");
    });
    document.addEventListener("click", (event) => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
    menu.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && menu.open) {
        menu.open = false;
        summary.focus();
      }
    });
    return menu;
  }

  const parentSection = (pathname) => {
    if (pathname === "/" || pathname.startsWith("/story/")) return "/";
    if (pathname === "/daily" || pathname.startsWith("/daily/")) return "/daily";
    if (pathname === "/weekly" || pathname.startsWith("/weekly/")) return "/weekly";
    if (pathname === "/community" || pathname.startsWith("/community/")) return "/community";
    if (pathname === "/storylines" || pathname.startsWith("/storyline/")) return "/storylines";
    if (pathname === "/playbook" || pathname.startsWith("/playbook/")) return "/playbook";
    if (pathname === "/map" || pathname.startsWith("/topic/")) return "/map";
    if (pathname === "/foundations" || pathname.startsWith("/foundations/")) return "/foundations";
    if (pathname === "/models" || pathname.startsWith("/models/")) return "/models";
    if (pathname === "/voices") return "/voices";
    if (pathname === "/subscribe") return "/subscribe";
    return "";
  };

  const current = chrome.dataset.siteSection || parentSection(window.location.pathname);
  nav.querySelectorAll("[data-site-destination]").forEach((link) => {
    if (link.dataset.siteDestination === current) {
      link.setAttribute("aria-current", "page");
    } else {
      link.removeAttribute("aria-current");
    }
  });

  // Desktop: the destinations also sit in the bar, as many as fit, in the
  // Desk's order. Copies, so the Desk still holds every destination; each copy
  // mirrors its Desk twin's update indicator (web/nav-updates.js decorates only
  // the Desk). site-chrome.css hides this nav at phone width.
  const bar = chrome.querySelector(".site-bar");
  const barNav = document.createElement("nav");
  barNav.className = "site-bar-nav";
  barNav.setAttribute("aria-label", tr("chrome.barNav", "Site sections"));
  const barPairs = Array.from(nav.querySelectorAll("[data-site-destination]"))
    .filter((link) => link.dataset.siteDestination !== "/subscribe")
    .map((deskLink) => {
      const link = document.createElement("a");
      link.href = deskLink.getAttribute("href");
      link.dataset.siteBarDestination = deskLink.dataset.siteDestination;
      const label = document.createElement("span");
      label.className = "site-bar-nav-label";
      label.textContent = deskLink.textContent.trim();
      link.append(label);
      if (deskLink.getAttribute("aria-current") === "page") link.setAttribute("aria-current", "page");
      barNav.append(link);
      return { link, deskLink };
    });
  // The room is measured from the bar, and a nav with no link to show is
  // hidden: even empty it cost its margins and one more gap in the bar's wrap,
  // which put the actions on a second row under text zoom.
  const fitBarNav = () => {
    const links = barPairs.map(({ link }) => link);
    barNav.hidden = false;
    links.forEach((link) => (link.hidden = false));
    const widths = links.map((link) => link.getBoundingClientRect().width);
    const px = (value) => parseFloat(value) || 0;
    const barStyle = getComputedStyle(bar);
    const navStyle = getComputedStyle(barNav);
    const width = (selector) => bar.querySelector(selector)?.getBoundingClientRect().width || 0;
    const available =
      bar.clientWidth - px(barStyle.paddingLeft) - px(barStyle.paddingRight) -
      width(".site-brand") - width(".site-bar-actions") - 2 * px(barStyle.columnGap) -
      px(navStyle.marginLeft) - px(navStyle.marginRight) - 1;
    const current = links.findIndex((link) => link.getAttribute("aria-current") === "page");
    const shown = new Set(barLinksToShow({ widths, gap: px(navStyle.columnGap), available, current }));
    links.forEach((link, index) => (link.hidden = !shown.has(index)));
    barNav.hidden = shown.size === 0;
  };
  const syncBarIndicators = () => {
    let changed = false;
    barPairs.forEach(({ link, deskLink }) => {
      const mirrored = Array.from(deskLink.querySelectorAll(".nav-update-dot, .nav-update-sr"), (node) => node.cloneNode(true));
      const current = Array.from(link.querySelectorAll(".nav-update-dot, .nav-update-sr"));
      if (mirrored.map((node) => node.outerHTML).join("") === current.map((node) => node.outerHTML).join("")) return;
      current.forEach((node) => node.remove());
      link.append(...mirrored);
      changed = true;
    });
    if (changed) fitBarNav();
  };
  if (bar && barPairs.length) {
    bar.querySelector(".site-bar-actions")?.before(barNav);
    if (barNav.parentNode) {
      fitBarNav();
      if ("ResizeObserver" in window) new ResizeObserver(fitBarNav).observe(bar);
      document.fonts?.ready?.then(fitBarNav, () => {});
      document.fonts?.addEventListener?.("loadingdone", fitBarNav);
      barNav.addEventListener("click", (event) => {
        const link = event.target.closest("a[data-site-bar-destination]");
        if (link) capture("site_nav_click", { destination: link.dataset.siteBarDestination, placement: "bar" });
      });
    }
  }
  nav.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-site-destination]");
    if (link) capture("site_nav_click", { destination: link.dataset.siteDestination, placement: "desk" });
  });

  document.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-subscribe-channel]");
    if (!link || event.__llmDigestSubscribeTracked) return;
    event.__llmDigestSubscribeTracked = true;
    try {
      const props = {
        channel: link.dataset.subscribeChannel || null,
        placement: link.dataset.subscribePlacement || null,
      };
      if (window.aiFeedPostHog?.capture) window.aiFeedPostHog.capture("subscribe_click", props);
      else window.posthog?.capture?.("subscribe_click", props);
    } catch {}
  });

  const groupNavigation = () => {
    let fallbackLinks = null;
    const groups = [
      ["catchUp", tr("nav.group.catchUp", "Catch up"), ["/", "/daily", "/weekly", "/community"]],
      ["follow", tr("nav.group.follow", "Follow"), ["/storylines"]],
      ["apply", tr("nav.group.apply", "Apply"), ["/playbook"]],
      ["understand", tr("nav.group.understand", "Understand"), ["/map", "/foundations", "/models", "/skills"]],
      ["more", tr("nav.group.more", "More"), ["/voices", "/subscribe"]],
    ];
    const descriptions = {
      "/": tr("nav.desc.home", "Ranked changes to your agent stack"),
      "/daily": tr("nav.desc.daily", "What changed today"),
      "/weekly": tr("nav.desc.weekly", "What you missed this week"),
      "/community": tr("nav.desc.community", "The recaps, retold as threads by the agent"),
      "/storylines": tr("nav.desc.storylines", "Developing stories over time"),
      "/playbook": tr("nav.desc.playbook", "Actionable engineering lessons"),
      "/map": tr("nav.desc.map", "Essential know-how for production agents"),
      "/foundations": tr("nav.desc.foundations", "Durable concept explainers"),
      "/models": tr("nav.desc.models", "Model pricing and capability radar"),
      "/skills": tr("nav.desc.skills", "Agent skills ranked by adoption"),
      "/voices": tr("nav.desc.voices", "Practitioner voices worth following"),
      "/subscribe": tr("nav.desc.subscribe", "Get the brief by email"),
    };
    groups.forEach(([id, label, destinations]) => {
      const section = document.createElement("section");
      section.className = "site-nav-group";
      const heading = document.createElement("p");
      heading.className = "site-nav-group-label";
      heading.textContent = label;
      const links = document.createElement("div");
      links.className = "site-nav-group-links";
      if (id === "more") fallbackLinks = links;
      destinations.forEach((destination) => {
        const link = nav.querySelector(`[data-site-destination="${destination}"]`);
        if (link) {
          const desc = descriptions[destination];
          if (desc && !link.querySelector(".site-nav-desc")) {
            const labelText = link.textContent.trim();
            link.textContent = "";
            const text = document.createElement("span");
            text.className = "site-nav-text";
            text.textContent = labelText;
            const sub = document.createElement("span");
            sub.className = "site-nav-desc";
            sub.textContent = desc;
            link.append(text, sub);
          }
          links.append(link);
        }
      });
      section.append(heading, links);
      nav.append(section);
    });
    const ungrouped = Array.from(nav.querySelectorAll(":scope > a[data-site-destination]"));
    ungrouped.forEach((link) => {
      if (fallbackLinks) fallbackLinks.append(link);
    });
  };
  groupNavigation();

  const deskContent = document.createElement("div");
  deskContent.className = "site-desk-content";
  deskContent.append(nav);

  // Move reading data: one primary action for where the reader is. In the
  // iPhone Home Screen app that is Paste; in a browser, Copy.
  const transferSection = document.createElement("section");
  transferSection.className = "site-nav-group site-transfer-group";
  const transferHeading = document.createElement("p");
  transferHeading.className = "site-nav-group-label";
  transferHeading.textContent = tr("transfer.title", "Move reading data");
  const transferHint = document.createElement("p");
  transferHint.className = "site-transfer-hint";
  transferHint.textContent = inApp
    ? tr("transfer.hintApp", "Copy your saved stories, Watchlist and follows in Safari, then paste them here.")
    : tr("transfer.hintBrowser", "Your saved stories, Watchlist and follows stay in this browser. Copy them here, then paste them in the other one.");
  const transferActions = document.createElement("div");
  transferActions.className = "site-transfer-actions";
  const copyButton = document.createElement("button");
  copyButton.type = "button";
  copyButton.textContent = tr("transfer.copy", "Copy reading data");
  const pasteButton = document.createElement("button");
  pasteButton.type = "button";
  pasteButton.textContent = tr("transfer.pasteAction", "Paste reading data");
  copyButton.className = inApp ? "site-transfer-quiet" : "site-transfer-primary";
  pasteButton.className = inApp ? "site-transfer-primary" : "site-transfer-quiet";
  transferActions.append(...(inApp ? [pasteButton, copyButton] : [copyButton, pasteButton]));
  const transferSlot = document.createElement("div");
  transferSlot.className = "site-transfer-slot";
  transferSection.append(transferHeading, transferHint, transferActions, transferSlot);
  deskContent.append(transferSection);

  // Notifications (web/push.js), drawn each time the Desk opens. It stays
  // hidden where push cannot work and while the server has no push key.
  const pushSection = document.createElement("section");
  pushSection.className = "site-nav-group site-transfer-group site-push-group";
  pushSection.hidden = true;
  deskContent.append(pushSection);

  const transferStatus = (text, isError) => {
    const line = document.createElement("p");
    line.className = isError ? "site-transfer-status is-error" : "site-transfer-status";
    line.setAttribute("role", "status");
    line.textContent = text;
    transferSlot.replaceChildren(line);
  };
  const transferLoadFailed = () => transferStatus(tr("transfer.loadFailed", "Couldn't open this. Check your connection and try again."), true);
  copyButton.addEventListener("click", () => {
    if (!hasReadingData()) {
      transferStatus(tr("transfer.empty", "Nothing to copy yet. Save a story or watch a topic first."), false);
      return;
    }
    const copy = copyReadingData();
    loadTransfer().then((transfer) => transfer.showCopyResult(transferSlot, copy, { surface: "desk" }), transferLoadFailed);
  });
  pasteButton.addEventListener("click", () => {
    const read = readClipboard();
    loadTransfer().then((transfer) => transfer.pasteInto(transferSlot, read, { inApp, surface: "desk" }), transferLoadFailed);
  });
  // On phones (480px and below) the bar keeps only Subscribe and the Desk, so
  // the site name fits beside them in every language. The theme button and
  // the languages are offered in the Desk instead; CSS shows this row only there.
  const phoneSettings = document.createElement("div");
  phoneSettings.className = "site-phone-settings";
  if (themeButton) {
    const phoneTheme = document.createElement("button");
    phoneTheme.type = "button";
    phoneTheme.className = "site-phone-theme";
    const themeIcons = themeButton.querySelectorAll(".ico");
    const themeLabel = document.createElement("span");
    const syncPhoneTheme = () => {
      themeLabel.textContent = themeButton.getAttribute("aria-label") || tr("chrome.themeToggle", "Toggle theme");
    };
    // The page's own script sets the bar button's label after this runs and on
    // every flip; the Desk row follows it.
    syncPhoneTheme();
    new MutationObserver(syncPhoneTheme).observe(themeButton, { attributes: true, attributeFilter: ["aria-label"] });
    phoneTheme.append(...Array.from(themeIcons, (icon) => icon.cloneNode(true)), themeLabel);
    phoneTheme.addEventListener("click", () => themeButton.click());
    phoneSettings.append(phoneTheme);
  }
  if (barLanguageMenu) {
    const phoneLanguages = document.createElement("div");
    phoneLanguages.className = "site-phone-languages";
    phoneLanguages.setAttribute("role", "group");
    phoneLanguages.setAttribute("aria-label", barLanguageMenu.querySelector("summary").getAttribute("aria-label"));
    const globe = document.createElement("span");
    globe.className = "ico ico-globe";
    globe.setAttribute("aria-hidden", "true");
    phoneLanguages.append(globe);
    barLanguageMenu.querySelectorAll(".site-language-current, .site-language-option").forEach((item) => {
      const copy = item.cloneNode(true);
      if (copy.matches("[data-language-link]")) copy.addEventListener("click", () => rememberLanguage(linkLocale(copy)));
      phoneLanguages.append(copy);
    });
    phoneSettings.prepend(phoneLanguages);
  }
  const visibleActions = actions ? Array.from(actions.children).filter((el) => !el.hidden) : [];
  // Emptied by the theme-button move above; leftover whitespace text nodes
  // defeat the CSS :empty guard, so the bordered container would render as
  // a stray hairline rule.
  if (visibleActions.length) {
    const settingsSection = document.createElement("section");
    settingsSection.className = "site-nav-group site-actions-group";
    const settingsHeading = document.createElement("p");
    settingsHeading.className = "site-nav-group-label";
    settingsHeading.textContent = tr("chrome.settings", "Settings");
    settingsSection.append(settingsHeading, actions);
    deskContent.append(settingsSection);
  } else if (actions) {
    actions.remove();
  }
  // The phone row opens the Desk, under its heading: at the end of the Desk a
  // reader scrolled past every destination to change language.
  if (phoneSettings.childElementCount) deskContent.prepend(phoneSettings);

  // Install, from the one controller above, as the first row of the Desk so a
  // reader finds it without scrolling. Hidden where install cannot work, and it
  // follows the controller because the prompt can arrive after this runs.
  const installRow = document.createElement("div");
  installRow.className = "site-install-row";
  const installButton = document.createElement("button");
  installButton.type = "button";
  const installLabel = document.createElement("span");
  installLabel.className = "site-nav-text";
  const installHint = document.createElement("span");
  installHint.className = "site-nav-desc";
  installHint.textContent = tr("install.hint", "Open LLM Digest from your Home Screen like an app");
  installButton.append(installLabel, installHint);
  installRow.append(installButton);
  const syncInstallRow = () => {
    const state = globalThis.aiFeedInstall.state();
    installRow.hidden = state !== "prompt" && state !== "ios";
    installLabel.textContent = state === "ios" ? tr("install.buttonIos", "Add to Home Screen") : tr("install.button", "Install app");
  };
  syncInstallRow();
  globalThis.aiFeedInstall.onChange(syncInstallRow);
  deskContent.prepend(installRow);

  const desk = createSheet({ className: "site-browse-dialog", title: tr("chrome.desk", "Editor's Desk") });
  desk.panel.append(deskContent);
  browseButton.setAttribute("aria-haspopup", "dialog");
  browseButton.setAttribute("aria-expanded", "false");
  desk.dialog.addEventListener("close", () => {
    browseButton.setAttribute("aria-expanded", "false");
    browseButton.focus();
  });

  const closeDesk = desk.shut;
  browseButton.addEventListener("click", () => {
    browseButton.setAttribute("aria-expanded", "true");
    desk.open();
    capture("editor_desk_open", {});
    if (!installRow.hidden) globalThis.aiFeedInstall.shown("desk");
    if (pushSupport !== "none") {
      loadPush().then(
        (push) => push.renderDeskSection(pushSection, { support: pushSupport, startInstall: () => globalThis.aiFeedInstall.start("push", closeDesk) }),
        () => {}
      );
    }
  });
  installButton.addEventListener("click", () => {
    globalThis.aiFeedInstall.start("desk", closeDesk).catch(() => {
      let status = installRow.querySelector(".site-install-status");
      if (!status) {
        status = document.createElement("p");
        status.className = "site-install-status";
        status.setAttribute("role", "status");
        installRow.append(status);
      }
      status.textContent = tr("install.loadFailed", "Couldn't open this. Check your connection and try again.");
    });
  });

  const updateDeskCount = () => {
    const count = Array.from(nav.querySelectorAll(".nav-update-dot")).reduce((sum, badge) => sum + (Number(badge.textContent) || 0), 0);
    browseButton.querySelector(".site-desk-count")?.remove();
    browseButton.querySelector(".nav-update-sr")?.remove();
    if (!count) return;
    const badge = document.createElement("span");
    badge.className = "site-desk-count";
    badge.textContent = String(count);
    badge.setAttribute("aria-hidden", "true");
    browseButton.append(badge);
    const sr = document.createElement("span");
    sr.className = "nav-update-sr";
    sr.textContent = ` ${count === 1 ? tr("chrome.unreadOne", "({count} new or updated item)", { count }) : tr("chrome.unreadMany", "({count} new or updated items)", { count })}`;
    browseButton.append(sr);
  };
  updateDeskCount();
  syncBarIndicators();
  new MutationObserver(() => {
    updateDeskCount();
    syncBarIndicators();
  }).observe(nav, {
    childList: true,
    subtree: true,
  });

  if (bar && "IntersectionObserver" in window) {
    const spacer = document.createElement("div");
    spacer.className = "site-bar-spacer";
    spacer.setAttribute("aria-hidden", "true");
    const sentinel = document.createElement("div");
    sentinel.className = "site-bar-sentinel";
    sentinel.setAttribute("aria-hidden", "true");
    // Keep the original bar in flow until its trailing edge has actually left
    // the viewport. A zero-height sentinel at the top engaged after only a few
    // pixels and covered the still-visible page heading.
    bar.after(spacer, sentinel);
    let resizeFrame = 0;
    // The fixed bar spans the viewport for its backdrop; its content keeps the
    // in-flow bar's page column, which differs per page, so nothing moves
    // sideways when it engages. Measured while the bar is in flow.
    const keepFlowColumn = () => {
      const rect = bar.getBoundingClientRect();
      const style = getComputedStyle(bar);
      bar.style.setProperty("--site-bar-inset-left", `${rect.left + parseFloat(style.paddingLeft)}px`);
      bar.style.setProperty(
        "--site-bar-inset-right",
        `${document.documentElement.clientWidth - rect.right + parseFloat(style.paddingRight)}px`
      );
    };
    // Page-level sticky bars (the weekly category nav) sit below the fixed bar.
    const publishOffset = () => {
      const fixed = bar.classList.contains("site-bar-fixed");
      document.documentElement.style.setProperty("--site-bar-offset", fixed ? `${bar.offsetHeight}px` : "0px");
    };
    // Every read comes before the two writes. A layout read between them saw the
    // spacer and the in-flow bar together, and the browser's scroll anchoring
    // moved the page down by the bar's height each time the bar engaged.
    const fixBar = () => {
      const flowHeight = bar.offsetHeight;
      keepFlowColumn();
      spacer.style.height = `${flowHeight}px`;
      bar.classList.add("site-bar-fixed");
    };
    const unfixBar = () => {
      bar.classList.remove("site-bar-fixed");
      spacer.style.height = "";
    };
    // Anchor jumps and keyboard focus stop below the fixed bar (the root's
    // scroll-padding-top in site-chrome.css). A jump from the top of the page
    // starts while the bar is still in flow, so this is always the height the
    // bar has once fixed, measured within one frame so nothing paints.
    const publishFixedHeight = () => {
      const fixed = bar.classList.contains("site-bar-fixed");
      if (!fixed) fixBar();
      root.style.setProperty("--site-bar-fixed-height", `${bar.offsetHeight}px`);
      if (!fixed) unfixBar();
    };
    const refreshFixedSpacer = () => {
      cancelAnimationFrame(resizeFrame);
      resizeFrame = requestAnimationFrame(() => {
        if (!bar.classList.contains("site-bar-fixed")) {
          publishFixedHeight();
          return;
        }
        // Measure the bar in its current in-flow responsive layout, then put
        // the fixed class back before the browser paints the resized frame.
        unfixBar();
        fixBar();
        publishOffset();
        publishFixedHeight();
      });
    };
    publishFixedHeight();
    window.addEventListener("resize", refreshFixedSpacer, { passive: true });
    new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        // A sentinel can also be non-intersecting below a short viewport. Only
        // its exit through the top edge means the in-flow bar has been passed.
        const engage = !entry.isIntersecting && entry.boundingClientRect.top < 0;
        if (bar.classList.contains("site-bar-fixed") === engage) return;
        if (engage) fixBar();
        else unfixBar();
        publishOffset();
      },
      { rootMargin: "0px" }
    ).observe(sentinel);
  }

  root.classList.add("site-chrome-enhanced");
})();

// Chinese has no spaces, so a headline wraps between any two characters and
// can split a word ("回/顧"). Mark word boundaries with <wbr> and keep words
// whole (site-chrome.css, .cjk-words).
(() => {
  const lang = (document.documentElement.lang || "").toLowerCase();
  if (!lang.startsWith("zh") || !("Segmenter" in Intl)) return;
  const segmenter = new Intl.Segmenter(lang, { granularity: "word" });
  const OPENING = /[「『（(《〈【〔“‘]$/;
  const done = new WeakMap();
  const keepWords = (heading) => {
    if (done.get(heading) === heading.textContent) return;
    const walker = document.createTreeWalker(heading, NodeFilter.SHOW_TEXT);
    const texts = [];
    while (walker.nextNode()) texts.push(walker.currentNode);
    for (const text of texts) {
      const parts = Array.from(segmenter.segment(text.data));
      if (parts.length < 2) continue;
      const fragment = document.createDocumentFragment();
      parts.forEach((part, index) => {
        // Punctuation stays on the line of the word before it.
        if (index && part.isWordLike && !OPENING.test(parts[index - 1].segment)) {
          fragment.append(document.createElement("wbr"));
        }
        fragment.append(part.segment);
      });
      text.replaceWith(fragment);
    }
    heading.classList.add("cjk-words");
    done.set(heading, heading.textContent);
  };
  const HEADINGS = "h1, h2, h3";
  document.querySelectorAll(HEADINGS).forEach(keepWords);
  // The feed renders its cards after load.
  new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes) {
        const owner = (node.nodeType === 1 ? node : record.target).closest?.(HEADINGS);
        if (owner) keepWords(owner);
        if (node.nodeType === 1) node.querySelectorAll(HEADINGS).forEach(keepWords);
      }
    }
  }).observe(document.body, { childList: true, subtree: true });
})();

// Offline fallback worker (web/sw.js). `?sw=off` is the reader-side kill switch:
// it skips registration and removes any worker this browser already has.
(() => {
  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
  // The home page rewrites its query string before this script runs, so read
  // the URL the browser navigated to.
  const entry = performance.getEntriesByType("navigation")[0];
  let off = false;
  try {
    off = new URL(entry ? entry.name : location.href).searchParams.get("sw") === "off";
  } catch {}
  const register = () => {
    try {
      if (off) {
        navigator.serviceWorker
          .getRegistrations()
          .then((all) => all.forEach((registration) => registration.unregister()))
          .catch(() => {});
        return;
      }
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    } catch {}
  };
  const idle = () => ("requestIdleCallback" in window ? requestIdleCallback(register) : setTimeout(register, 1));
  if (document.readyState === "complete") idle();
  else window.addEventListener("load", idle, { once: true });
})();
