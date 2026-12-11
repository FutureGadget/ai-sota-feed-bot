/*
 * Where Bubble Buddy stands, as pure functions: no DOM, no Three.js.
 *
 *   Home      = { edgeX: 'left'|'right', x, edgeY: 'top'|'bottom', y }
 *               px from those viewport edges; stored in localStorage.
 *   Placement = { kind: 'home' }
 *             | { kind: 'carried' }
 *             | { kind: 'perched', el, u, pinned }
 *               (stage.js owns the DOM side of a Placement)
 *   Gesture   = rest -> pressed -> carrying -> rest  (see `gesture`)
 *
 * Rects are plain { left, top, right, bottom, width, height } objects in
 * viewport px, as getBoundingClientRect returns them.
 */

export const HOME_VERSION = 1;
const HOME_MAX_PX = 20000;

/** Parse the stored Home. Anything malformed or out of range is null. */
export function parseHome(raw) {
  if (typeof raw !== 'string') return null;
  let v;
  try { v = JSON.parse(raw); } catch { return null; }
  if (!v || typeof v !== 'object' || v.v !== HOME_VERSION) return null;
  const okPx = (n) => typeof n === 'number' && Number.isFinite(n) && n >= 0 && n <= HOME_MAX_PX;
  if (v.edgeX !== 'left' && v.edgeX !== 'right') return null;
  if (v.edgeY !== 'top' && v.edgeY !== 'bottom') return null;
  if (!okPx(v.x) || !okPx(v.y)) return null;
  return { edgeX: v.edgeX, x: v.x, edgeY: v.edgeY, y: v.y };
}

export function serializeHome(home) {
  return JSON.stringify({ v: HOME_VERSION, edgeX: home.edgeX, x: home.x, edgeY: home.edgeY, y: home.y });
}

/** The Home that keeps `rect` where it is, measured from its nearest edges. */
export function homeFromRect(rect, viewport) {
  const left = rect.left + rect.width / 2 < viewport.width / 2;
  const top = rect.top + rect.height / 2 < viewport.height / 2;
  const px = (n) => Math.max(0, Math.round(n));
  return {
    edgeX: left ? 'left' : 'right',
    x: px(left ? rect.left : viewport.width - rect.right),
    edgeY: top ? 'top' : 'bottom',
    y: px(top ? rect.top : viewport.height - rect.bottom),
  };
}

// --- gesture -----------------------------------------------------------------
// Events: { type: 'down'|'move'|'up'|'cancel', id, x, y, pointerType } and
// { type: 'escape' }. Effects: null | 'tap' | 'pickup' | 'move' | 'drop' |
// 'drop-in-place' | 'revert'.

export const SLOP = { mouse: 5, pen: 5, touch: 10 };
export const REST = Object.freeze({ kind: 'rest' });

export function gesture(g, ev, { draggable = true } = {}) {
  const same = ev.id !== undefined && ev.id === g.id;
  switch (g.kind) {
    case 'rest':
      if (ev.type === 'down') {
        return { g: { kind: 'pressed', id: ev.id, pointerType: ev.pointerType, x0: ev.x, y0: ev.y }, effect: null };
      }
      return { g, effect: null };
    case 'pressed':
      if (ev.type === 'escape') return { g: REST, effect: null };
      if (!same) return { g, effect: null };
      if (ev.type === 'up') return { g: REST, effect: 'tap' };
      if (ev.type === 'cancel') return { g: REST, effect: null };
      if (ev.type === 'move') {
        const slop = SLOP[g.pointerType] ?? SLOP.mouse;
        if (Math.hypot(ev.x - g.x0, ev.y - g.y0) <= slop) return { g, effect: null };
        if (!draggable) return { g: REST, effect: null };
        return { g: { kind: 'carrying', id: g.id }, effect: 'pickup' };
      }
      return { g, effect: null };
    case 'carrying':
      if (ev.type === 'escape') return { g: REST, effect: 'revert' };
      if (!same) return { g, effect: null };
      if (ev.type === 'move') return { g, effect: 'move' };
      if (ev.type === 'up') return { g: REST, effect: 'drop' };
      if (ev.type === 'cancel') return { g: REST, effect: 'drop-in-place' };
      return { g, effect: null };
    default:
      return { g: REST, effect: null };
  }
}

// --- perch -------------------------------------------------------------------
// `size` describes the buddy's box: { width, height, feet, body } where `feet`
// is the px from its top to where the feet rest and `body` is the body's width.

// `edgeBand`: the feet must be within this many px below a component's top
// edge to stand on it, so a drop over the middle of a long card or list row
// stays a free Home.
export const PERCH = { minWidth: 48, minHeight: 24, maxViewportShare: 0.5, minVisible: 0.75, edgeBand: 40 };

/** Where the buddy's box goes to stand on `rect`'s top edge near `feetX`. */
export function seat(rect, feetX, size, bounds) {
  const inset = Math.min(size.body / 2, rect.width / 2);
  const x = Math.min(Math.max(feetX, rect.left + inset), rect.right - inset);
  const maxLeft = Math.max(bounds.left, bounds.right - size.width);
  const left = Math.min(Math.max(x - size.width / 2, bounds.left), maxLeft);
  const u = rect.width > 0 ? (x - rect.left) / rect.width : 0.5;
  return { left, top: rect.top - size.feet, u };
}

/** Fraction of the seated box's height inside the viewport. */
export function seatVisibility(rect, size, viewport) {
  const top = rect.top - size.feet;
  const seen = Math.min(viewport.height, top + size.height) - Math.max(0, top);
  return Math.max(0, seen) / size.height;
}

export function perchable(rect, viewport, size) {
  if (rect.width < PERCH.minWidth || rect.height < PERCH.minHeight) return false;
  if (rect.width * rect.height > PERCH.maxViewportShare * viewport.width * viewport.height) return false;
  if (rect.top < 0 || rect.top > viewport.height) return false;
  return seatVisibility(rect, size, viewport) >= PERCH.minVisible;
}

/** The innermost eligible candidate whose top edge is just above `feet`, or null. Candidates are innermost first. */
export function pickPerch(candidates, feet, viewport, size) {
  for (const c of candidates) {
    const r = c.rect;
    const under = feet.x >= r.left && feet.x <= r.right
      && feet.y >= r.top && feet.y <= Math.min(r.bottom, r.top + PERCH.edgeBand);
    if (under && perchable(r, viewport, size)) return c;
  }
  return null;
}

// --- clear spot --------------------------------------------------------------
// On a wide screen the configured corner can sit over the page's content (the
// home page's right rail at 1280px). Before an appearance at that corner, the
// DOM side tests `probePoints` of `cornerBox` for text or controls and skips
// the appearance when it finds any. A reader's own Home or perch is never
// tested: they put it there. Phones keep the corner as it is.

export const CLEAR_SPOT = { minViewportWidth: 641, cols: 4, rows: 5, inset: 8 };

/** The box the configured corner gives, in viewport px; null when an offset is not plain px. */
export function cornerBox(position, { width, height, offsetX, offsetY }, viewport) {
  if (typeof offsetX !== 'number' || typeof offsetY !== 'number') return null;
  const left = position.includes('left') ? offsetX : Math.max(0, viewport.width - width - offsetX);
  const top = position.includes('top') ? offsetY : viewport.height - height - offsetY;
  return { left, top, right: left + width, bottom: top + height, width, height };
}

/** A cols x rows grid of points inside `box`, `inset` px in from its edges. */
export function probePoints(box, { cols, rows, inset } = CLEAR_SPOT) {
  const points = [];
  const w = Math.max(0, box.width - inset * 2), h = Math.max(0, box.height - inset * 2);
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      points.push({
        x: box.left + inset + (cols > 1 ? (w * c) / (cols - 1) : w / 2),
        y: box.top + inset + (rows > 1 ? (h * r) / (rows - 1) : h / 2),
      });
    }
  }
  return points;
}

/** Whether an appearance at the configured corner has to pass the clear-spot test. */
export function needsClearSpot({ viewportWidth, floating, storedHome, placementKind }) {
  return floating && viewportWidth >= CLEAR_SPOT.minViewportWidth && !storedHome && placementKind === 'home';
}
