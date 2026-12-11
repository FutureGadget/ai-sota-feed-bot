/*
 * The DOM side of Bubble Buddy's placement: applies a Placement to the
 * floating container, stores the reader's Home, finds perch candidates,
 * draws the drop-target ring and keeps a perched buddy on its seat.
 * The stage never touches the page's own elements beyond reading their
 * rects and listening (passively) to the one it sits on.
 */
import { parseHome, serializeHome, homeFromRect, pickPerch, seat, seatVisibility, cornerBox, probePoints } from './placement.js';

const FLIGHT_MS = 420, FLIGHT_ARC = 34;
const SAFE = {
  top: 'env(safe-area-inset-top, 0px)', bottom: 'env(safe-area-inset-bottom, 0px)',
  left: 'env(safe-area-inset-left, 0px)', right: 'env(safe-area-inset-right, 0px)',
};

const cssLen = (v) => (typeof v === 'number' ? v + 'px' : v);
const viewport = () => ({ width: document.documentElement.clientWidth, height: window.innerHeight });
const boxOf = (r) => ({ left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height });

// What a reader reads or presses. A point over one of these, or over a text
// node's own line box, is content the buddy must not cover.
const CONTROL = 'a[href], button, input, select, textarea, summary, label, [role="button"], [role="link"]';
const MEDIA = 'img, video, canvas, svg, iframe';

function contentAt(x, y, ignore) {
  const el = document.elementsFromPoint(x, y).find((n) => !ignore.contains(n));
  if (!el || el === document.body || el === document.documentElement) return false;
  if (el.closest(CONTROL) || el.closest(MEDIA)) return true;
  const range = document.createRange();
  for (const node of el.childNodes) {
    if (node.nodeType !== 3 || !node.textContent.trim()) continue;
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) {
      if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return true;
    }
  }
  return false;
}

/** True when text or a control lies under the box the configured corner gives. */
export function cornerCoversContent(container, opts) {
  const box = cornerBox(opts.position, opts, viewport());
  if (!box) return false;
  return probePoints(box).some((p) => contentAt(p.x, p.y, container));
}

function isPinned(el) {
  for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
    const p = getComputedStyle(n).position;
    if (p === 'fixed' || p === 'sticky') return true;
  }
  return false;
}

/**
 * @param container the buddy's root element (a child of document.body)
 * @param opts      the instance options (position, width, height, offsets, perch, homeKey, zIndex)
 * @param size      () => { width, height, feet, body } in px, from the scene
 * @param react     (name) => void, the mascot's reaction registry
 */
export function createStage({ container, opts, size, react }) {
  let placement = { kind: 'home' };
  let carriedFrom = null;
  let flight = null;          // { dx, dy, at }
  let ring = null, ringFor = null;
  let unlisten = null;

  // --- Home ------------------------------------------------------------------
  function readHome() {
    try { return parseHome(localStorage.getItem(opts.homeKey)); } catch { return null; }
  }
  function writeHome(home) {
    try {
      if (home) localStorage.setItem(opts.homeKey, serializeHome(home));
      else localStorage.removeItem(opts.homeKey);
    } catch {}
  }

  function anchorCorner(s) {
    const vert = opts.position.includes('top') ? 'top' : 'bottom';
    s[vert] = cssLen(opts.offsetY);
    // Never anchor a fixed element with `right` (iOS Safari phantom gutter, 2026-06-22).
    if (opts.position.includes('left')) s.left = cssLen(opts.offsetX);
    else s.left = `max(0px, calc(100% - ${opts.width}px - ${cssLen(opts.offsetX)}))`;
  }

  function anchorHome(s, home) {
    const w = opts.width, h = opts.height;
    const maxLeft = `calc(100% - ${w}px - ${SAFE.right})`;
    const fromLeft = home.edgeX === 'left' ? `${home.x}px` : `calc(100% - ${w}px - ${home.x}px)`;
    s.left = `clamp(${SAFE.left}, ${fromLeft}, ${maxLeft})`;
    const lo = home.edgeY === 'top' ? SAFE.top : SAFE.bottom;
    const hi = `calc(100% - ${h}px - ${home.edgeY === 'top' ? SAFE.bottom : SAFE.top})`;
    s[home.edgeY] = `clamp(${lo}, ${home.y}px, ${hi})`;
  }

  function reset(position) {
    const s = container.style;
    s.position = position;
    s.left = s.top = s.right = s.bottom = 'auto';
    s.transform = '';
    return s;
  }

  // --- placements -------------------------------------------------------------
  function goHome() {
    stopListening();
    placement = { kind: 'home' };
    const s = reset('fixed');
    const home = readHome();
    if (home) anchorHome(s, home); else anchorCorner(s);
  }

  function perch(el, u) {
    stopListening();
    placement = { kind: 'perched', el, u, pinned: isPinned(el) };
    const s = reset(placement.pinned ? 'fixed' : 'absolute');
    s.left = s.top = '0px';
    listen(el);
    follow(true);
  }

  // The perch's seat in viewport px, or a reason it has none.
  function seatNow() {
    const { el, u } = placement;
    if (!el.isConnected || !el.getClientRects().length) return { lost: true };
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) return { lost: true };
    const sz = size(), vp = viewport();
    const at = seat(boxOf(r), r.left + u * r.width, sz, { left: 0, right: vp.width });
    return { at, visible: seatVisibility(r, sz, vp) };
  }

  // Move the container so its untransformed box lands on the seat. Works for
  // any containing block: it corrects by the measured difference.
  function follow(force) {
    const s = seatNow();
    if (s.lost) return 'lost';
    const box = container.getBoundingClientRect();
    const baseLeft = box.left - (flight ? flight.x : 0), baseTop = box.top - (flight ? flight.y : 0);
    const dx = s.at.left - baseLeft, dy = s.at.top - baseTop;
    if (force || Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) {
      container.style.left = (parseFloat(container.style.left) || 0) + dx + 'px';
      container.style.top = (parseFloat(container.style.top) || 0) + dy + 'px';
    }
    return s.visible > 0 ? 'ok' : 'offscreen';
  }

  // --- flights: an arc from where the buddy was to where it now stands ----------
  function flyFrom(from) {
    const to = container.getBoundingClientRect();
    flight = { dx: from.left - to.left, dy: from.top - to.top, at: performance.now(), x: 0, y: 0 };
    stepFlight(flight.at);
  }
  function stepFlight(t) {
    if (!flight) return false;
    const k = Math.min((t - flight.at) / FLIGHT_MS, 1);
    const e = k < 0.5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2;
    flight.x = flight.dx * (1 - e);
    flight.y = flight.dy * (1 - e) - FLIGHT_ARC * 4 * k * (1 - k);
    container.style.transform = k < 1 ? `translate3d(${flight.x}px,${flight.y}px,0)` : '';
    if (k < 1) return false;
    flight = null;
    return true;
  }

  // --- the perch's reactions (passive; the page keeps every event) -------------
  function listen(el) {
    let lastInput = 0;
    const press = () => react('press');
    const focusIn = () => react('focus', true);
    const focusOut = (e) => { if (!el.contains(e.relatedTarget)) react('focus', false); };
    const input = () => {
      const t = performance.now();
      if (t - lastInput > 160) { lastInput = t; react('type'); }
    };
    const o = { passive: true };
    el.addEventListener('pointerdown', press, o);
    el.addEventListener('focusin', focusIn, o);
    el.addEventListener('focusout', focusOut, o);
    el.addEventListener('input', input, o);
    if (el.contains(document.activeElement)) react('focus', true);
    unlisten = () => {
      el.removeEventListener('pointerdown', press, o);
      el.removeEventListener('focusin', focusIn, o);
      el.removeEventListener('focusout', focusOut, o);
      el.removeEventListener('input', input, o);
      react('focus', false);
    };
  }
  function stopListening() { if (unlisten) { unlisten(); unlisten = null; } }

  // --- perch candidates and the drop-target ring --------------------------------
  function candidatesAt(x, y) {
    if (!opts.perch) return [];
    const hit = document.elementsFromPoint(x, y).find((n) => !container.contains(n) && n !== ring);
    const out = [];
    for (let n = hit; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      if (n.closest('dialog, [popover]')) return [];
      if (n.matches(opts.perch)) out.push({ el: n, rect: boxOf(n.getBoundingClientRect()) });
    }
    return out;
  }

  function target(x, y) {
    return pickPerch(candidatesAt(x, y), { x, y }, viewport(), size());
  }

  function showRing(el) {
    if (!ring) {
      ring = document.createElement('div');
      ring.setAttribute('aria-hidden', 'true');
      ring.style.cssText = [
        'position:fixed', 'left:0', 'top:0', 'pointer-events:none', 'box-sizing:border-box',
        'border:2px solid var(--accent,#d0262d)', 'box-shadow:0 0 0 4px color-mix(in srgb, var(--accent,#d0262d) 18%, transparent)',
        'opacity:0', 'transition:opacity .16s ease', `z-index:${opts.zIndex - 1}`, 'display:none',
      ].join(';');
      document.body.appendChild(ring);
    }
    if (!el) { ringFor = null; ring.style.opacity = '0'; return; }
    const pad = 3, vp = viewport();
    const r = el.getBoundingClientRect();
    const left = Math.max(0, r.left - pad), right = Math.min(vp.width, r.right + pad);
    const radius = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0;
    Object.assign(ring.style, {
      display: 'block', opacity: '1',
      transform: `translate3d(${left}px,${r.top - pad}px,0)`,
      width: right - left + 'px', height: r.height + pad * 2 + 'px',
      borderRadius: radius ? radius + pad + 'px' : '6px',
    });
    ringFor = el;
  }

  // --- public ---------------------------------------------------------------------
  return {
    get placement() { return placement; },
    get hasHome() { return readHome() !== null; },
    home: goHome,

    /** Called before each appearance: keep a perch only while its seat is in view. */
    prepare() {
      if (placement.kind !== 'perched') return;
      const s = seatNow();
      if (s.lost || s.visible < 0.75) goHome(); else follow(true);
    },

    pickUp() {
      carriedFrom = placement;
      if (placement.kind === 'perched') stopListening();
      flight = null;
      placement = { kind: 'carried' };
      reset('fixed').left = '0px';
      container.style.top = '0px';
    },

    /** Move the carried box so its top-left is at (x, y); returns the feet point. */
    carry(x, y) {
      container.style.transform = `translate3d(${x}px,${y}px,0)`;
      const sz = size();
      const feet = { x: x + sz.width / 2, y: y + sz.feet };
      const t = target(feet.x, feet.y);
      if ((t && t.el) !== ringFor) showRing(t && t.el);
      return feet;
    },

    /** Put the carried buddy down at its feet point; returns 'perched' or 'home'. */
    drop(feet) {
      const from = container.getBoundingClientRect();
      showRing(null);
      const t = target(feet.x, feet.y);
      if (t) {
        perch(t.el, (feet.x - t.rect.left) / t.rect.width);
        flyFrom(from);
        return 'perched';
      }
      writeHome(homeFromRect(from, viewport()));
      goHome();
      return 'home';
    },

    /** Stay exactly where the pointer let go. */
    dropInPlace() {
      showRing(null);
      writeHome(homeFromRect(container.getBoundingClientRect(), viewport()));
      goHome();
    },

    /** Escape: back to where it was picked up. */
    revert() {
      const from = container.getBoundingClientRect();
      showRing(null);
      const p = carriedFrom;
      if (p && p.kind === 'perched' && p.el.isConnected) perch(p.el, p.u); else goHome();
      flyFrom(from);
    },

    /** Keyboard move by (dx, dy) px; stores the new Home. */
    nudge(dx, dy) {
      const r = container.getBoundingClientRect(), vp = viewport();
      const left = Math.min(Math.max(r.left + dx, 0), Math.max(0, vp.width - r.width));
      const top = Math.min(Math.max(r.top + dy, 0), Math.max(0, vp.height - r.height));
      writeHome(homeFromRect({ left, top, right: left + r.width, bottom: top + r.height, width: r.width, height: r.height }, vp));
      flight = null;
      goHome();
    },

    /** Forget the stored Home and go back to the configured corner. */
    resetHome() {
      const from = container.getBoundingClientRect();
      writeHome(null);
      goHome();
      flyFrom(from);
    },

    /**
     * Per frame while on screen. Returns 'landed' once a flight ends, 'fell'
     * when the perch went away (the buddy is already on its way home),
     * 'offscreen' when the seat left the viewport, else null.
     */
    frame(t) {
      let status = null;
      if (placement.kind === 'perched') {
        const f = follow(false);
        if (f === 'lost') {
          const from = container.getBoundingClientRect();
          goHome();
          flyFrom(from);
          return 'fell';
        }
        if (f === 'offscreen' && !flight) status = 'offscreen';
      }
      if (stepFlight(t)) status = 'landed';
      return status;
    },

    destroy() {
      stopListening();
      if (ring && ring.parentNode) ring.parentNode.removeChild(ring);
      ring = null;
    },
  };
}
