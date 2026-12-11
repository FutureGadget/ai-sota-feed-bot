/*
 * Bubble Buddy - a portable, modular 3D mascot (WebGL / Three.js).
 *
 * A genuinely 3D cute-and-intelligent character (a glossy, bespectacled blue
 * bubble with an idea-antenna) that hops in at random intervals, wobbles like
 * jelly, watches the pointer, and tucks away again. The floating buddy can be
 * picked up and put down anywhere, or on a page component, where it sits and
 * reacts to it (placement.js, stage.js). Decorative and defensive: any failure
 * (no WebGL, missing local asset, etc.) silently no-ops so the host page is
 * never affected.
 *
 * Usage (see README.md):
 *   1. Drop-in: <script type="module" src="/mascot/mascot.js"></script>
 *      floats one buddy in the bottom-right corner (92x114 below 640px).
 *      window.BubbleBuddyConfig = {...} before import tweaks it; = false opts out.
 *   2. Declarative: each [data-bubble-buddy] element gets its own buddy.
 *   3. Programmatic: createBubbleBuddy({ mount, position, ... }).appearNow().
 *
 * Performance contract:
 *   - Three.js is imported (once, shared) only on the first appearance.
 *   - The render loop, and every per-frame perch read, runs only while a buddy
 *     is on screen; parked between appearances and while the tab is hidden.
 *   - Fixed/absolute overlay: no layout shift, no page style changes.
 *   - Skips itself under prefers-reduced-motion and remembers a dismissal.
 */
import { gesture, REST, needsClearSpot } from './placement.js';
import { createStage, cornerCoversContent } from './stage.js';

const DEFAULT_THREE_URL = '/mascot/vendor/three.module.min.js';

const DEFAULT_TIPS = [
  'What changed today? ✨', 'All caught up? 🫧', 'I remember that story.',
  'Low-hype, promise.', 'Read it. You’re done.', 'New storyline brewing…',
  'Fresh digest is up!', 'No doomscroll here.',
];

// What counts as a component to sit on; placement.js and stage.js add the
// size, edge, headroom and dialog rules. No `a[href]` or `h3`: a feed
// headline is an h3 link, and a drop there means the story row around it.
const DEFAULT_PERCH = [
  '[data-buddy-perch]', 'article', 'section', 'aside', 'details', 'figure', 'table',
  'nav', 'header', 'footer', 'form', 'button', '[role="button"]', 'input', 'select',
  'textarea', 'img', 'video', 'h1', 'h2', 'li', '.card',
].join(',');

const DEFAULTS = {
  mount: null,                 // Element | CSS selector | null (→ document.body)
  position: 'bottom-right',    // bottom-right | bottom-left | top-right | top-left | fill
  offsetX: 18, offsetY: 14,    // px (or any CSS length, e.g. a calc() with env(safe-area-*))
  width: 150, height: 185,     // px (ignored for 'fill' - fills the mount)
  zIndex: 60,
  interactive: true,           // poke-to-react + dismiss ×; false → pointer-events:none decoration
  autostart: true,             // schedule random appearances on its own
  firstDelayMin: 7000, firstDelayMax: 14000,
  gapMin: 50000, gapMax: 110000,
  dwellMin: 6500, dwellMax: 12000,
  enterMs: 950, leaveMs: 700,
  tips: null,                  // array of strings → overrides DEFAULT_TIPS
  dismissible: true,           // show the × and remember the opt-out
  storageKey: 'bubbleBuddy',   // sessionStorage key for the dismissal
  respectReducedMotion: true,
  colors: null,                // partial palette override, e.g. { spark: '#ff5577' }
  threeUrl: DEFAULT_THREE_URL,
  ariaLabel: 'Bubble, the mascot',
  draggable: true,             // floating + interactive only: pick it up and put it down
  perch: DEFAULT_PERCH,        // CSS selector of components it can sit on; false: never perch
  homeKey: 'bubbleBuddyHome',  // localStorage key for where the reader put it
};

// Motion and framing, in scene units (the body is about 1 unit in radius) and ms.
const FLOOR_Y = -1.06;           // where the feet rest and the contact shadow lies
const FACE_CAMERA = -0.08;       // head tilt (rad) that points the face at the raised camera
const ARM_X = 0.98;              // shoulder pivot, just inside the body's side
const HOP_MS = 460, HOP_HEIGHT = 0.3, REACT_MS = 1100;
const LOOK_REACH_PX = 360;       // pointer distance at which the eyes are turned all the way
const LOOK_HOLD_MS = 3500;       // how long the eyes stay on a pointer that stopped moving
const DISMISS_PEEK_MS = 4000;    // touch: how long the × stays after a tap or a drop
const KEY_STEP = 24, KEY_STEP_BIG = 96;
const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
const POINTER_EVENTS = { pointerdown: 'down', pointermove: 'move', pointerup: 'up', pointercancel: 'cancel', lostpointercapture: 'cancel' };
const KEY_DROP_QUIET_MS = 800;   // arrow keys auto-repeat: one keyboard drop once they go quiet

/**
 * The page and the buddy talk through two events on `document`, so the module
 * needs nothing from the page's scripts.
 *
 *   REACT_EVENT, page -> buddy:  detail { name: 'cheer', summon?: boolean }
 *     Plays a PAGE_REACTIONS entry while the buddy is on screen. `summon: true`
 *     also brings a hidden, started, undismissed buddy on screen first.
 *   USAGE_EVENT, buddy -> page:  detail { type, placement, pointerType, perch }
 *     type:        'poke' | 'drop' | 'dismiss' (reader actions only)
 *     placement:   'home' | 'perched' | null (anchored instances)
 *     pointerType: 'mouse' | 'touch' | 'pen' | 'keyboard' | null (unknown)
 *     perch:       lowercase tag name of the component it sits on, else null
 */
export const REACT_EVENT = 'bubblebuddy:react';
export const USAGE_EVENT = 'bubblebuddy';

// --- shared, cross-instance Three.js loader (imported at most once) ----------
let THREE = null;
let threePromise = null;
function loadThree(url) {
  if (THREE) return Promise.resolve(THREE);
  if (!threePromise) {
    threePromise = import(/* @vite-ignore */ url)
      .then((m) => { THREE = m; return m; })
      .catch((e) => { threePromise = null; throw e; });
  }
  return threePromise;
}

// --- pure helpers ------------------------------------------------------------
function rand(a, b) { return a + Math.random() * (b - a); }
function easeInCubic(t) { return t * t * t; }
function easeOutCubic(t) { return 1 - Math.pow(1 - t, 3); }
function clamp(v, a, b) { return Math.min(Math.max(v, a), b); }
// GLSL smoothstep; edges may be given high-to-low.
function sstep(a, b, v) { const k = clamp((v - a) / (b - a), 0, 1); return k * k * (3 - 2 * k); }
function now() { return performance.now(); }

/**
 * Create one mascot instance. Returns a small control API; nothing is rendered
 * until the first appearance (auto-scheduled when `autostart`, or `appearNow()`).
 */
export function createBubbleBuddy(userOpts = {}) {
  const opts = Object.assign({}, DEFAULTS, userOpts);

  // per-instance state
  let renderer, scene, camera, buddy, rig, envTarget, pop = [];
  let container, canvas, tip, hit, dismissBtn, stage = null;
  let raf = 0, lastTip = -1, lastFrame = 0;
  let state = 'hidden';          // hidden | entering | idle | leaving
  let stateAt = 0, dwell = 0, scheduleTimer = 0;
  let blinkAt = 0, blinking = 0, blinkAgain = false, extraBlinks = 0, reactUntil = 0;
  // Expression channels, each eased 0..1: `joy` through a poke, `carry` while
  // held, `alert` (wide eyes, brows up) while held or surprised, `glow` while
  // focus is inside its perch. `wobble` is the jelly spring every landing and
  // poke kicks, `tilt` the spring that swings it with the carry velocity,
  // `lean` the gaze pull of a scroll, `look` where the eyes point.
  let joy = 0, carry = 0, alert = 0, glow = 0;
  let wobble = 0, wobbleV = 0, tilt = 0, tiltV = 0, lean = 0, hopAt = 0;
  let surpriseUntil = 0, flashAt = -Infinity, focusInPerch = false;
  const look = { x: 0, y: 0 };
  const pointer = { x: 0, y: 0, at: -Infinity };
  // The reader's hand on the buddy: the gesture reducer's state, the grab
  // offset inside the box, the carry's horizontal velocity (px/s) and the
  // feet point the stage last reported.
  let g = REST, grab = null, carryVX = 0, lastMove = null, feet = null, peekTimer = 0, keyDropTimer = 0;
  let summoned = null;           // the page reaction a summon plays once the buddy is idle
  let fig = null;                // on-screen figure metrics in px, from the scene
  let listeners = [];
  let lastScrollT = 0, lastScrollY = 0;
  let started = false, destroyed = false, wired = false, floating = false, draggable = false;
  let themeObserver = null, sizeObserver = null;

  const TIPS = (opts.tips && opts.tips.length) ? opts.tips : DEFAULT_TIPS;
  const REDUCED_MOTION = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const FINE_POINTER = matchMedia('(hover: hover) and (pointer: fine)').matches;
  const isDismissed = () => {
    try { return sessionStorage.getItem(opts.storageKey) === 'off'; } catch { return false; }
  };
  const onScreen = () => state !== 'hidden' && state !== 'leaving' && !!rig;
  function on(target, type, fn, o) {
    target.addEventListener(type, fn, o);
    listeners.push(() => target.removeEventListener(type, fn, o));
  }

  // ---------------------------------------------------------------------------
  // Theme-aware palette (brand defaults; `opts.colors` overrides any key)
  // ---------------------------------------------------------------------------
  function palette() {
    const dark = document.documentElement.getAttribute('data-theme') === 'dark';
    const base = dark
      ? { body: 0x6aa6ff, foot: 0x548ff5, glow: 0xbcdcff, blush: 0xff86ab, iris: 0x5a9bff,
          pupil: 0x0a1330, mouth: 0x101a40, tongue: 0xff8fa8, brow: 0x16224a, frame: 0xeaf1ff,
          spark: 0xffd45e, bubble: 0xbcd8ff, shadow: 0x000000 }
      : { body: 0x5c9dff, foot: 0x4a86f0, glow: 0xd4e7ff, blush: 0xff86ab, iris: 0x4d90ff,
          pupil: 0x0d1a3a, mouth: 0x18244f, tongue: 0xff8fa8, brow: 0x22325e, frame: 0x1b2a4a,
          spark: 0xffc93f, bubble: 0x86b6ff, shadow: 0x1e3a8a };
    return opts.colors ? Object.assign(base, opts.colors) : base;
  }

  // ---------------------------------------------------------------------------
  // DOM scaffolding - positioned per `mount` + `position`
  // ---------------------------------------------------------------------------
  function resolveMount() {
    let m = opts.mount;
    if (typeof m === 'string') m = document.querySelector(m);
    return m || document.body;
  }

  // Offsets are numbers by default but may be any CSS length (the mobile
  // drop-in default passes a calc() with env(safe-area-inset-*)), so only
  // append 'px' to real numbers.
  const cssLen = (v) => (typeof v === 'number' ? v + 'px' : v);
  function buildDom() {
    const mountEl = resolveMount();
    const toBody = mountEl === document.body;
    const fill = opts.position === 'fill';
    floating = toBody && !fill;
    draggable = opts.interactive && opts.draggable && floating;

    // Only the hit button takes pointer input; the rest of the box lets the
    // page below keep its taps and scrolls.
    container = document.createElement('div');
    container.className = 'bubble-buddy';
    if (!opts.interactive) container.setAttribute('aria-hidden', 'true');
    container.style.cssText = ['pointer-events:none', 'display:none', `z-index:${opts.zIndex}`].join(';');
    if (fill) {
      container.style.position = toBody ? 'fixed' : 'absolute';
      container.style.inset = '0';
      container.style.width = '100%';
      container.style.height = '100%';
    } else {
      container.style.width = opts.width + 'px';
      container.style.height = opts.height + 'px';
    }
    if (!toBody) {
      container.style.position = 'absolute';
      if (getComputedStyle(mountEl).position === 'static') mountEl.style.position = 'relative';
      if (!fill) {
        container.style[opts.position.includes('top') ? 'top' : 'bottom'] = cssLen(opts.offsetY);
        container.style[opts.position.includes('left') ? 'left' : 'right'] = cssLen(opts.offsetX);
      }
    }

    canvas = document.createElement('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    canvas.style.cssText = 'width:100%;height:100%;display:block;pointer-events:none';
    container.appendChild(canvas);

    tip = document.createElement('div');
    tip.style.cssText = [
      'position:absolute', 'left:50%', 'top:-6px', 'transform:translate(-50%,-100%) scale(.8)',
      'transform-origin:bottom center', 'background:var(--card,#fff)', 'color:var(--fg,#1a1a1a)',
      'border:1px solid var(--border,#e5e5e5)', 'border-radius:12px', 'padding:6px 11px',
      'font:600 12.5px/1.3 system-ui,-apple-system,Segoe UI,Roboto,sans-serif',
      'white-space:nowrap', 'box-shadow:0 4px 14px rgba(0,0,0,.12)',
      'opacity:0', 'transition:opacity .2s ease, transform .2s ease', 'pointer-events:none',
    ].join(';');
    container.appendChild(tip);

    if (opts.interactive) buildHit();
    if (opts.dismissible && opts.interactive) buildDismiss();
    mountEl.appendChild(container);
    if (floating) {
      stage = createStage({ container, opts, size: figure, react });
      stage.home();
    }

    themeObserver = new MutationObserver(() => {
      if (!buddy) return;
      applyPalette();
      react('theme', document.documentElement.getAttribute('data-theme') === 'dark');
    });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  }

  // The one pointer target: a transparent button over the body's silhouette
  // (sized by layoutFigure), so a scroll that starts beside the body still
  // scrolls the page.
  function buildHit() {
    hit = document.createElement('button');
    hit.type = 'button';
    hit.className = 'bubble-buddy-hit';
    hit.setAttribute('aria-label', draggable
      ? `Poke ${opts.ariaLabel}. Arrow keys move it, Home puts it back in the corner.`
      : `Poke ${opts.ariaLabel}`);
    hit.style.cssText = [
      'position:absolute', 'left:15%', 'top:28%', 'width:70%', 'height:56%',
      'margin:0', 'padding:0', 'border:0', 'border-radius:50%', 'background:transparent',
      'outline:none', 'pointer-events:auto', `touch-action:${draggable ? 'none' : 'manipulation'}`,
      'user-select:none', '-webkit-user-select:none', '-webkit-touch-callout:none',
      '-webkit-tap-highlight-color:transparent', `cursor:${draggable ? 'grab' : 'pointer'}`,
    ].join(';');
    for (const type of Object.keys(POINTER_EVENTS)) hit.addEventListener(type, onHitPointer);
    hit.addEventListener('keydown', onHitKey);
    hit.addEventListener('focus', () => {
      if (hit.matches(':focus-visible')) hit.style.boxShadow = '0 0 0 2px var(--bg,#fff), 0 0 0 4px var(--accent,#d0262d)';
    });
    hit.addEventListener('blur', () => { hit.style.boxShadow = 'none'; });
    container.appendChild(hit);
    container.addEventListener('focusin', stayOnScreen);
  }

  function stayOnScreen() {
    if (state !== 'leaving') return;
    dwell = rand(opts.dwellMin, opts.dwellMax);
    setState('idle');
  }

  // A 32px tap area around the 20px ×.
  function buildDismiss() {
    dismissBtn = document.createElement('button');
    dismissBtn.type = 'button';
    dismissBtn.title = 'Hide the mascot for now';
    dismissBtn.setAttribute('aria-label', 'Hide the mascot');
    dismissBtn.style.cssText = [
      'position:absolute', 'right:0', 'top:0', 'width:32px', 'height:32px', 'margin:0', 'padding:0',
      'border:none', 'background:transparent', 'cursor:pointer', 'pointer-events:auto',
      'opacity:0', 'transition:opacity .15s ease', '-webkit-tap-highlight-color:transparent',
    ].join(';');
    const face = document.createElement('span');
    face.textContent = '×';
    face.setAttribute('aria-hidden', 'true');
    face.style.cssText = [
      'position:absolute', 'right:2px', 'top:2px', 'width:20px', 'height:20px', 'border-radius:50%',
      'display:flex', 'align-items:center', 'justify-content:center',
      'background:var(--card,#fff)', 'color:var(--muted,#6b7280)', 'font:700 14px/1 system-ui',
      'box-shadow:0 1px 5px rgba(0,0,0,.18)',
    ].join(';');
    dismissBtn.appendChild(face);
    // A click with detail 0 is the keyboard activating the button; older
    // Safari sends pointer clicks with no pointer type.
    dismissBtn.addEventListener('click', (e) => { report('dismiss', e.pointerType || (e.detail === 0 ? 'keyboard' : null)); dismiss(); });
    const show = () => { clearTimeout(peekTimer); dismissBtn.style.opacity = '1'; };
    const hideSoon = (ms) => {
      clearTimeout(peekTimer);
      peekTimer = setTimeout(() => {
        if (container && !container.contains(document.activeElement)) dismissBtn.style.opacity = '0';
      }, ms);
    };
    // Fine pointer: while hovering the body or the ×, with a grace period to
    // cross the gap between them. Touch: a few seconds after a tap or a drop.
    if (FINE_POINTER) {
      for (const el of [hit, dismissBtn]) {
        el.addEventListener('pointerenter', (e) => { if (e.pointerType === 'mouse') show(); });
        el.addEventListener('pointerleave', (e) => { if (e.pointerType === 'mouse') hideSoon(500); });
      }
    }
    container.addEventListener('focusin', show);
    container.addEventListener('focusout', (e) => { if (!container.contains(e.relatedTarget)) hideSoon(0); });
    peekDismiss = (pointerType) => { if (pointerType !== 'mouse') { show(); hideSoon(DISMISS_PEEK_MS); } };
    container.appendChild(dismissBtn);
  }
  let peekDismiss = () => {};

  function dismiss() {
    try { sessionStorage.setItem(opts.storageKey, 'off'); } catch {}
    clearTimeout(scheduleTimer);
    stopLoop();
    if (container) container.style.display = 'none';
    setState('hidden');
  }

  // Tells the page what the reader did. A throwing listener never reaches the buddy.
  function report(type, pointerType) {
    const p = stage ? stage.placement : null;
    const detail = {
      type,
      placement: p ? p.kind : null,
      pointerType,
      perch: p && p.kind === 'perched' ? p.el.tagName.toLowerCase() : null,
    };
    try { document.dispatchEvent(new CustomEvent(USAGE_EVENT, { detail })); } catch {}
  }

  // ---------------------------------------------------------------------------
  // The reader's hand: gestures, keyboard, reactions
  // ---------------------------------------------------------------------------
  function onHitPointer(e) {
    if (e.type === 'pointerdown') {
      if (state === 'hidden' || state === 'leaving') return;
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      e.preventDefault();
      try { hit.setPointerCapture(e.pointerId); } catch {}
    }
    const ev = { type: POINTER_EVENTS[e.type], id: e.pointerId, x: e.clientX, y: e.clientY, pointerType: e.pointerType };
    const pressed = g;
    const r = gesture(g, ev, { draggable });
    g = r.g;
    if (r.effect) GESTURE_EFFECTS[r.effect](e, pressed);
  }

  function onCarryKey(e) {
    if (e.key !== 'Escape') return;
    e.preventDefault();
    e.stopPropagation();
    const id = g.id;
    const r = gesture(g, { type: 'escape' });
    g = r.g;
    if (r.effect) GESTURE_EFFECTS[r.effect](e);
    try { hit.releasePointerCapture(id); } catch {}
  }

  function moveCarry(e) {
    const t = now(), vw = document.documentElement.clientWidth, vh = window.innerHeight;
    const x = clamp(e.clientX - grab.dx, 0, Math.max(0, vw - opts.width));
    const y = clamp(e.clientY - grab.dy, 0, Math.max(0, vh - opts.height));
    if (lastMove && t > lastMove.t) carryVX += (((x - lastMove.x) / (t - lastMove.t)) * 1000 - carryVX) * 0.35;
    lastMove = { x, t };
    feet = stage.carry(x, y);
  }

  function endCarry(placed) {
    document.removeEventListener('keydown', onCarryKey, true);
    hit.style.cursor = 'grab';
    grab = lastMove = null;
    if (placed === 'home') wobbleV -= 1.8;
    if (state === 'idle') setState('idle');
  }

  const GESTURE_EFFECTS = {
    tap: (e) => { onPoke(e.pointerType); peekDismiss(e.pointerType); },
    // Held by the point first pressed, so the buddy catches up with the pointer.
    pickup: (e, pressed) => {
      const r = container.getBoundingClientRect();
      grab = { dx: pressed.x0 - r.left, dy: pressed.y0 - r.top };
      carryVX = 0;
      stage.pickUp();
      hit.style.cursor = 'grabbing';
      if (dismissBtn) { clearTimeout(peekTimer); dismissBtn.style.opacity = '0'; }
      document.addEventListener('keydown', onCarryKey, true);
      moveCarry(e);
    },
    move: moveCarry,
    drop: (e) => { moveCarry(e); endCarry(stage.drop(feet)); report('drop', e.pointerType); peekDismiss(e.pointerType); },
    'drop-in-place': () => { stage.dropInPlace(); endCarry('home'); },
    revert: () => { stage.revert(); endCarry('revert'); },
  };

  function onHitKey(e) {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onPoke('keyboard'); return; }
    if (!draggable || g.kind !== 'rest') return;
    const arrow = ARROWS[e.key];
    if (arrow) {
      const step = e.shiftKey ? KEY_STEP_BIG : KEY_STEP;
      stage.nudge(arrow[0] * step, arrow[1] * step);
    } else if (e.key === 'Home') {
      stage.resetHome();
    } else return;
    e.preventDefault();
    if (state === 'idle') setState('idle');
    clearTimeout(keyDropTimer);
    keyDropTimer = setTimeout(() => report('drop', 'keyboard'), KEY_DROP_QUIET_MS);
  }

  // What the page may ask for (REACT_EVENT). Kept apart from REACTIONS, which
  // are the buddy's own and change freely.
  const PAGE_REACTIONS = { cheer };

  function onReact(e) {
    const d = e.detail;
    if (!d || typeof d !== 'object' || !Object.hasOwn(PAGE_REACTIONS, d.name)) return;
    const play = PAGE_REACTIONS[d.name];
    if (onScreen()) { play(); return; }
    if (d.summon !== true) return;
    if (state === 'leaving') { stayOnScreen(); play(); return; }
    // Everything a scheduled appearance respects, plus the scroll deferral in
    // appear(). The pending scheduled appearance is replaced, not added to:
    // after this one leaves, the normal gap applies.
    if (!started || destroyed || (opts.dismissible && isDismissed())) return;
    summoned = play;
    clearTimeout(scheduleTimer);
    appear();
  }

  // Ambient and perch reactions. None summons the buddy: each runs only while
  // it is on screen, and none says an English sentence (the site ships in
  // several languages and the mascot has no dictionary).
  const REACTIONS = {
    theme: (dark) => {
      blinking = now(); extraBlinks = 1; flashAt = now();
      showTip(dark ? '🌙' : '☀️');
    },
    scroll: (dy) => {
      wobbleV -= clamp(dy * 0.004, -0.35, 0.35);
      lean = clamp(lean + dy * 0.01, -1, 1);
    },
    press: () => { const t = now(); hopAt = t; reactUntil = Math.max(reactUntil, t + 520); wobbleV += 1.4; },
    focus: (inside) => { focusInPerch = inside; },
    type: () => { wobbleV += 0.7; },
    fall: () => { surpriseUntil = now() + 1000; wobbleV += 1.2; },
  };
  function react(name, arg) {
    if (name === 'focus') REACTIONS.focus(arg);
    else if (onScreen()) REACTIONS[name](arg);
  }

  // ---------------------------------------------------------------------------
  // Three.js scene
  // ---------------------------------------------------------------------------
  // Each part registers how it takes its colors, so a theme flip or a `colors`
  // override re-tints the whole character through this one list.
  const tints = [];
  function applyPalette() { const p = palette(); for (const fn of tints) fn(p); }

  // The body is a sphere of revolution pushed toward a mochi: `pear` widens it
  // below the equator so the weight sits low.
  const BODY = { width: 1.04, height: 0.95, pear: 0.14 };
  const girth = (uy) => 1 + BODY.pear * sstep(0.5, -0.7, uy);
  // z of the body's front surface under the point (x, y): where a face part sits.
  function onBody(x, y) {
    const uy = y / BODY.height, g = girth(uy), ux = x / (BODY.width * g);
    return Math.sqrt(Math.max(0, 1 - ux * ux - uy * uy)) * g;
  }

  // Paint extra detail into a lit material: `color` runs on the surface color,
  // `glow` on the emitted light, both with the object-space position `vObj`.
  // Three caches programs by the text of onBeforeCompile, which is identical for
  // every painted material, so each one needs its own `key`.
  function paint(mat, key, uniforms, glsl) {
    mat.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, uniforms);
      shader.vertexShader = shader.vertexShader
        .replace('#include <common>', '#include <common>\nvarying vec3 vObj;')
        .replace('#include <begin_vertex>', '#include <begin_vertex>\nvObj = position;');
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', `#include <common>\nvarying vec3 vObj;\n${glsl.decl}`)
        .replace('#include <color_fragment>', `#include <color_fragment>\n${glsl.color}`)
        .replace('#include <emissivemap_fragment>', `#include <emissivemap_fragment>\n${glsl.glow}`)
        .replace('#include <lights_physical_fragment>', `#include <lights_physical_fragment>\n${glsl.matte || ''}`);
    };
    mat.customProgramCacheKey = () => key;
    return mat;
  }

  // Gradient skin, blush and mouth are painted on the body, so they follow its
  // curve and its squash without a seam. `uJoy` opens the smile into a grin.
  const BODY_PAINT = {
    decl: `
      uniform vec3 uTop; uniform vec3 uBottom; uniform vec3 uBlush;
      uniform vec3 uMouth; uniform vec3 uTongue; uniform vec3 uRim; uniform float uJoy;
      float bbInk = 0.0;
      float bbArc(vec2 p, vec2 sc, float ra, float rb) {
        p.x = abs(p.x);
        return ((sc.y * p.x > sc.x * p.y) ? length(p - sc * ra) : abs(length(p) - ra)) - rb;
      }`,
    color: `{
      vec3 c = mix(uBottom, uTop, smoothstep(-0.85, 0.75, vObj.y));
      float front = smoothstep(0.0, 0.3, vObj.z);
      vec2 cheek = vec2(abs(vObj.x) - 0.66, vObj.y + 0.42) * vec2(1.0, 1.45);
      c = mix(c, uBlush, (1.0 - smoothstep(0.02, 0.21, length(cheek))) * 0.62 * front);
      vec2 m = vObj.xy - vec2(0.0, -0.36);
      float smile = bbArc(vec2(m.x, -m.y), vec2(0.891, 0.454), 0.105, 0.026);
      float grin = max(length(m + vec2(0.0, 0.03)) - 0.125, m.y + 0.03) - 0.012;
      float mouth = (1.0 - smoothstep(-0.008, 0.008, mix(smile, grin, uJoy))) * front;
      float tongue = (1.0 - smoothstep(0.075, 0.095, length(m + vec2(0.0, 0.17)))) * uJoy;
      diffuseColor.rgb = mix(c, mix(uMouth, uTongue, tongue), mouth);
      bbInk = mouth * (1.0 - tongue);
    }`,
    glow: `{
      float rim = pow(1.0 - saturate(dot(normal, normalize(vViewPosition))), 2.6);
      totalEmissiveRadiance += uRim * rim * 0.28 * (1.0 - bbInk);
    }`,
    // The mouth is ink, not jelly: no gloss over it.
    matte: 'material.clearcoat *= 1.0 - bbInk; material.sheenColor *= 1.0 - bbInk;',
  };

  // The eye is one dark glossy bead: iris and pupil are painted on it and slide
  // with `uLook`; the two catchlights stay put, as reflections do.
  const EYE_PAINT = {
    decl: 'uniform vec3 uIris; uniform vec3 uPupil; uniform vec2 uLook;',
    color: `{
      vec2 q = vObj.xy - uLook * 0.16;
      float r = length(q);
      vec3 iris = mix(uIris * 0.25, uIris * 1.35, smoothstep(0.30, -0.62, q.y));
      iris = mix(iris, uPupil, smoothstep(0.50, 0.78, r) * 0.75);
      vec3 c = mix(uPupil, iris, 1.0 - smoothstep(0.72, 0.78, r));
      diffuseColor.rgb = mix(c, uPupil, 1.0 - smoothstep(0.38, 0.44, r));
    }`,
    glow: `{
      vec2 h = vObj.xy - uLook * 0.04;
      float big = 1.0 - smoothstep(0.19, 0.23, length(h - vec2(-0.30, 0.34)));
      float small = 1.0 - smoothstep(0.08, 0.11, length(h - vec2(0.30, -0.36)));
      totalEmissiveRadiance += vec3(big + small * 0.85) * step(0.0, vObj.z);
    }`,
  };

  const VIEW_VERTEX =
    'varying vec3 vN; varying vec3 vP;' +
    'void main(){ vN = normalize(normalMatrix*normal);' +
    ' vec4 mv = modelViewMatrix*vec4(position,1.0); vP = mv.xyz;' +
    ' gl_Position = projectionMatrix*mv; }';

  // A soap bubble: clear in the middle, tinted at the rim, one highlight.
  function makeBubbleMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: { uColor: { value: new THREE.Color() }, uOpacity: { value: 1 } },
      vertexShader: VIEW_VERTEX,
      fragmentShader:
        'uniform vec3 uColor; uniform float uOpacity; varying vec3 vN; varying vec3 vP;' +
        'void main(){ vec3 n = normalize(vN);' +
        ' float rim = pow(1.0 - max(dot(n, normalize(-vP)), 0.0), 2.4) * 1.5;' +
        ' float spot = smoothstep(0.90, 0.96, dot(n, normalize(vec3(-0.5, 0.62, 0.6))));' +
        ' float glint = smoothstep(0.84, 0.97, dot(n, normalize(vec3(0.5, -0.56, 0.66)))) * 0.3;' +
        ' gl_FragColor = vec4(mix(uColor, vec3(1.0), spot), clamp(rim + 0.07 + spot + glint, 0.0, 1.0) * uOpacity);' +
        ' gl_FragColor = linearToOutputTexel(gl_FragColor); }',
      transparent: true, depthWrite: false,
    });
  }

  // A soft round falloff on a flat quad: the contact shadow under the feet.
  function makeShadowMaterial() {
    return new THREE.ShaderMaterial({
      uniforms: { uColor: { value: new THREE.Color() }, uOpacity: { value: 0 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
      fragmentShader:
        'uniform vec3 uColor; uniform float uOpacity; varying vec2 vUv;' +
        'void main(){ float d = 1.0 - smoothstep(0.0, 0.5, length(vUv - 0.5));' +
        ' gl_FragColor = vec4(uColor, d * d * uOpacity);' +
        ' gl_FragColor = linearToOutputTexel(gl_FragColor); }',
      transparent: true, depthWrite: false,
    });
  }

  function drawTexture(size, draw) {
    const c = document.createElement('canvas');
    c.width = c.height = size;
    draw(c.getContext('2d'), size);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }
  const haloTexture = () => drawTexture(128, (g, s) => {
    const grad = g.createRadialGradient(s / 2, s / 2, 0, s / 2, s / 2, s / 2);
    grad.addColorStop(0, 'rgba(255,255,255,.95)');
    grad.addColorStop(0.3, 'rgba(255,255,255,.4)');
    grad.addColorStop(1, 'rgba(255,255,255,0)');
    g.fillStyle = grad; g.fillRect(0, 0, s, s);
  });
  // A four-point sparkle with pinched sides.
  const starTexture = () => drawTexture(96, (g, s) => {
    const h = s / 2, pinch = s * 0.07;
    g.translate(h, h);
    g.beginPath(); g.moveTo(0, -h);
    for (let i = 1; i <= 4; i++) {
      const a = (i * Math.PI) / 2, m = a - Math.PI / 4;
      g.quadraticCurveTo(Math.sin(m) * pinch, -Math.cos(m) * pinch, Math.sin(a) * h, -Math.cos(a) * h);
    }
    g.fillStyle = '#fff'; g.fill();
  });

  // Studio lighting as an environment map: a cool dome, a big soft key from the
  // upper left (the body's main highlight), a fill, a back rim and a warm floor
  // bounce. Baked once per instance, then the studio itself is thrown away.
  function buildStudio() {
    const studio = new THREE.Scene();
    const dome = new THREE.Mesh(new THREE.SphereGeometry(14, 24, 16), new THREE.MeshBasicMaterial({ side: THREE.BackSide }));
    dome.material.color.setRGB(0.3, 0.38, 0.56);
    studio.add(dome);
    const softbox = (w, h, x, y, z, r, g, b) => {
      const box = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ side: THREE.DoubleSide }));
      box.material.color.setRGB(r, g, b);
      box.position.set(x, y, z); box.lookAt(0, 0, 0);
      studio.add(box);
    };
    softbox(5, 5, -6, 7, 6, 6, 6, 6);
    softbox(4, 8, 8, 1, 3, 1.2, 1.5, 2.1);
    softbox(8, 3, 2, 5, -8, 4, 4.4, 5);
    softbox(14, 14, 0, -7, 0, 0.6, 0.62, 0.7);
    const pmrem = new THREE.PMREMGenerator(renderer);
    envTarget = pmrem.fromScene(studio, 0.03);
    pmrem.dispose();
    studio.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } });
    scene.environment = envTarget.texture;
  }

  function buildBuddy() {
    buddy = new THREE.Group();
    rig = { eyes: [], smiles: [], brows: [], arms: [], feet: [], bubbles: [] };
    const color = (hex) => new THREE.Color(hex);
    const white = color(0xffffff);

    // --- Body ---------------------------------------------------------------
    const profile = [];
    for (let i = 0; i <= 56; i++) {
      const uy = -Math.cos((i / 56) * Math.PI);
      profile.push(new THREE.Vector2(Math.sqrt(1 - uy * uy) * girth(uy), uy * BODY.height));
    }
    const bodyGeo = new THREE.LatheGeometry(profile, 80);
    bodyGeo.scale(BODY.width, 1, 1);
    const bodyU = {
      uTop: { value: color() }, uBottom: { value: color() }, uBlush: { value: color() },
      uMouth: { value: color() }, uTongue: { value: color() }, uRim: { value: color() }, uJoy: { value: 0 },
    };
    const bodyMat = paint(new THREE.MeshPhysicalMaterial({
      roughness: 0.36, clearcoat: 1, clearcoatRoughness: 0.12,
      sheen: 0.25, sheenRoughness: 0.55,
      iridescence: 0.18, iridescenceIOR: 1.3, iridescenceThicknessRange: [140, 380],
    }), 'bubble-buddy-body', bodyU, BODY_PAINT);
    tints.push((p) => {
      bodyU.uTop.value.set(p.body).lerp(white, 0.22);
      bodyU.uBottom.value.set(p.body).offsetHSL(0.012, 0.05, -0.07);
      bodyU.uBlush.value.set(p.blush);
      bodyU.uMouth.value.set(p.mouth);
      bodyU.uTongue.value.set(p.tongue);
      bodyU.uRim.value.set(p.glow);
      bodyMat.sheenColor.set(p.glow);
    });
    buddy.add(new THREE.Mesh(bodyGeo, bodyMat));
    rig.bodyU = bodyU;

    const limbMat = new THREE.MeshPhysicalMaterial({ roughness: 0.4, clearcoat: 0.7, clearcoatRoughness: 0.2 });
    tints.push((p) => limbMat.color.set(p.foot));

    // --- Eyes: big, wide-set, low on the face (big forehead) ----------------
    const EYE = { x: 0.385, y: -0.06, rx: 0.25, ry: 0.3, rz: 0.17 };
    const eyeZ = onBody(EYE.x, EYE.y) - 0.05;
    const eyeU = { uIris: { value: color() }, uPupil: { value: color() }, uLook: { value: new THREE.Vector2() } };
    const eyeMat = paint(new THREE.MeshPhysicalMaterial({
      roughness: 0.2, clearcoat: 1, clearcoatRoughness: 0.05, envMapIntensity: 0.22,
    }), 'bubble-buddy-eye', eyeU, EYE_PAINT);
    const inkMat = new THREE.MeshStandardMaterial({ roughness: 0.35 });
    tints.push((p) => { eyeU.uIris.value.set(p.iris); eyeU.uPupil.value.set(p.pupil); inkMat.color.set(p.pupil); });
    rig.eyeU = eyeU;
    const eyeGeo = new THREE.SphereGeometry(1, 40, 32);
    const smileGeo = new THREE.TorusGeometry(0.16, 0.042, 10, 24, Math.PI);
    const smileCapGeo = new THREE.SphereGeometry(0.042, 10, 8);
    for (const sx of [-1, 1]) {
      const eye = new THREE.Mesh(eyeGeo, eyeMat);
      eye.position.set(sx * EYE.x, EYE.y, eyeZ);
      eye.scale.set(EYE.rx, EYE.ry, EYE.rz);
      eye.userData.ry = EYE.ry;
      buddy.add(eye);
      rig.eyes.push(eye);
      // The happy "^ ^" eye that replaces it mid-poke.
      const smile = new THREE.Group();
      smile.add(new THREE.Mesh(smileGeo, inkMat));
      for (const cx of [-0.16, 0.16]) {
        const cap = new THREE.Mesh(smileCapGeo, inkMat);
        cap.position.x = cx;
        smile.add(cap);
      }
      smile.position.set(sx * EYE.x, EYE.y - 0.07, eyeZ + 0.09);
      smile.visible = false;
      buddy.add(smile);
      rig.smiles.push(smile);
    }

    // --- Brows: short and high, inner ends up (the innocent tilt) ------------
    const browMat = new THREE.MeshStandardMaterial({ roughness: 0.5 });
    tints.push((p) => browMat.color.set(p.brow));
    const browGeo = new THREE.CapsuleGeometry(0.032, 0.11, 4, 10);
    for (const sx of [-1, 1]) {
      const brow = new THREE.Mesh(browGeo, browMat);
      const bx = sx * 0.37, by = 0.37;
      brow.position.set(bx, by, onBody(bx, by) + 0.005);
      brow.rotation.set(-0.42, sx * 0.36, Math.PI / 2 - sx * 0.2, 'YXZ');
      brow.userData.baseY = by;
      buddy.add(brow);
      rig.brows.push(brow);
    }

    // --- Glasses: the "smart" cue - thin round frames, bridge, temples -------
    const frameMat = new THREE.MeshPhysicalMaterial({ roughness: 0.28, metalness: 0.35, clearcoat: 1, clearcoatRoughness: 0.1 });
    tints.push((p) => frameMat.color.set(p.frame));
    const glasses = new THREE.Group();
    const LENS = { r: 0.34, z: eyeZ + EYE.rz + 0.035, turn: 0.2 };
    const ringGeo = new THREE.TorusGeometry(LENS.r, 0.026, 12, 56);
    for (const sx of [-1, 1]) {
      const ring = new THREE.Mesh(ringGeo, frameMat);
      ring.position.set(sx * EYE.x, EYE.y, LENS.z);
      ring.rotation.y = sx * LENS.turn;
      glasses.add(ring);
      const hinge = new THREE.Vector3(sx * (EYE.x + LENS.r * Math.cos(LENS.turn)), EYE.y + 0.04, LENS.z - LENS.r * Math.sin(LENS.turn));
      const ear = hinge.clone().add(new THREE.Vector3(sx * 0.07, 0.02, -0.36));
      glasses.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.LineCurve3(hinge, ear), 4, 0.02, 8), frameMat));
    }
    const gap = EYE.x - LENS.r * Math.cos(LENS.turn);
    const bridge = new THREE.QuadraticBezierCurve3(
      new THREE.Vector3(-gap, EYE.y + 0.05, LENS.z + 0.06),
      new THREE.Vector3(0, EYE.y + 0.11, LENS.z + 0.09),
      new THREE.Vector3(gap, EYE.y + 0.05, LENS.z + 0.06),
    );
    glasses.add(new THREE.Mesh(new THREE.TubeGeometry(bridge, 10, 0.024, 8), frameMat));
    buddy.add(glasses);

    // --- Idea antenna: a bendy stalk with a glowing bulb ---------------------
    const antenna = new THREE.Group();
    antenna.position.set(0.04, BODY.height - 0.03, 0);
    const bulbAt = new THREE.Vector3(0.13, 0.4, 0);
    const stalk = new THREE.QuadraticBezierCurve3(new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0.26, 0), bulbAt);
    antenna.add(new THREE.Mesh(new THREE.TubeGeometry(stalk, 14, 0.03, 10), limbMat));
    const bulbMat = new THREE.MeshStandardMaterial({ roughness: 0.35, emissiveIntensity: 0.3 });
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.115, 28, 20), bulbMat);
    bulb.position.copy(bulbAt);
    const haloMat = new THREE.SpriteMaterial({ map: (rig.haloTex = haloTexture()), blending: THREE.AdditiveBlending, depthWrite: false, transparent: true });
    const halo = new THREE.Sprite(haloMat);
    halo.position.copy(bulbAt);
    tints.push((p) => { bulbMat.color.set(p.spark); bulbMat.emissive.set(p.spark); haloMat.color.set(p.spark); });
    antenna.add(bulb, halo);
    buddy.add(antenna);
    Object.assign(rig, { antenna, bulb, halo });

    // --- Stubby arms (pivot at the shoulder) and pigeon-toed feet ------------
    const limbGeo = new THREE.SphereGeometry(1, 24, 18);
    for (const sx of [-1, 1]) {
      const arm = new THREE.Group();
      arm.position.set(sx * ARM_X, -0.3, 0.3);
      const hand = new THREE.Mesh(limbGeo, limbMat);
      hand.position.set(sx * 0.16, -0.05, 0);
      hand.scale.set(0.22, 0.17, 0.18);
      arm.add(hand);
      arm.userData.side = sx;
      buddy.add(arm);
      rig.arms.push(arm);

      const foot = new THREE.Mesh(limbGeo, limbMat);
      foot.position.set(sx * 0.37, -0.9, 0.28);
      foot.scale.set(0.24, 0.15, 0.33);
      foot.rotation.y = sx * -0.35;
      foot.userData.baseY = -0.9;
      buddy.add(foot);
      rig.feet.push(foot);
    }

    // --- A few soap bubbles rising past its sides ----------------------------
    rig.bubbleGeo = new THREE.SphereGeometry(1, 20, 14);
    rig.bubbleMat = makeBubbleMaterial();
    tints.push((p) => rig.bubbleMat.uniforms.uColor.value.set(p.bubble));
    for (let i = 0; i < 3; i++) {
      const b = new THREE.Mesh(rig.bubbleGeo, rig.bubbleMat.clone());
      b.scale.setScalar(0.06 + i * 0.025);
      b.userData = { side: i % 2 ? 1 : -1, x: 1.12 + i * 0.04, speed: 0.09 + i * 0.025, start: Math.random(), sway: Math.random() * 6 };
      tints.push((p) => b.material.uniforms.uColor.value.set(p.bubble));
      buddy.add(b);
      rig.bubbles.push(b);
    }
    rig.starMat = new THREE.SpriteMaterial({ map: (rig.starTex = starTexture()), depthWrite: false, transparent: true });
    tints.push((p) => rig.starMat.color.set(p.spark));

    buddy.scale.setScalar(0.001);
    scene.add(buddy);

    // Contact shadow: lives in the scene, not on the buddy, so it stays flat on
    // the floor while the body sways and hops above it.
    const shadowMat = makeShadowMaterial();
    tints.push((p) => shadowMat.uniforms.uColor.value.set(p.shadow));
    rig.shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), shadowMat);
    rig.shadow.rotation.x = -Math.PI / 2;
    rig.shadow.position.y = FLOOR_Y;
    scene.add(rig.shadow);
  }

  function wireLifecycleListeners() {
    if (wired) return;
    wired = true;
    on(document, 'visibilitychange', () => { if (document.hidden) stopLoop(); else if (state !== 'hidden') startLoop(); });
    lastScrollY = window.scrollY;
    on(document, 'scroll', () => {
      lastScrollT = now();
      const y = window.scrollY, dy = y - lastScrollY;
      lastScrollY = y;
      if (dy) react('scroll', dy);
    }, { passive: true, capture: true });
    if (!opts.interactive) return;
    // The eyes follow a fine pointer, and glance at any tap or click so touch
    // readers get eye contact too.
    const glance = (e) => {
      if (!container || container.style.display === 'none') return;
      const r = container.getBoundingClientRect();
      pointer.x = clamp((e.clientX - (r.left + r.width / 2)) / LOOK_REACH_PX, -1, 1);
      pointer.y = clamp((r.top + r.height * 0.45 - e.clientY) / LOOK_REACH_PX, -1, 1);
      pointer.at = now();
    };
    if (FINE_POINTER) on(document, 'pointermove', glance, { passive: true });
    on(document, 'pointerdown', glance, { passive: true, capture: true });
  }

  // Where the figure is inside its box, in px: the feet line, the body's width
  // and the hit ellipse. Projected from the scene at rest, so it holds at any
  // box size.
  function layoutFigure(w, h) {
    const px = (x, y, z) => {
      const v = new THREE.Vector3(x, y, z).project(camera);
      return { x: ((v.x + 1) / 2) * w, y: ((1 - v.y) / 2) * h };
    };
    const c = px(0, 0, 0), top = px(0, BODY.height, 0), bottom = px(0, -BODY.height, 0);
    const rx = px(BODY.width * girth(-0.5), 0, 0).x - c.x;
    fig = { width: w, height: h, feet: px(0, FLOOR_Y, 0.28).y, body: rx * 2 };
    if (hit) Object.assign(hit.style, {
      left: c.x - rx + 'px', top: top.y + 'px', width: rx * 2 + 'px', height: bottom.y - top.y + 'px',
    });
  }
  function figure() {
    return fig || { width: opts.width, height: opts.height, feet: opts.height * 0.9, body: opts.width * 0.75 };
  }

  async function ensureScene() {
    if (renderer) return true;
    if (!window.WebGLRenderingContext) return false;
    try { await loadThree(opts.threeUrl); } catch { return false; }
    if (destroyed) return false;
    if (!container) buildDom();

    const w = container.clientWidth || opts.width, h = container.clientHeight || opts.height;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
      renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
      renderer.setSize(w, h, false);

      scene = new THREE.Scene();
      // Slightly above eye level, so the buddy looks up at the reader.
      camera = new THREE.PerspectiveCamera(34, w / h, 0.1, 100);
      camera.position.set(0, 0.94, 6.1);
      camera.lookAt(0, 0.42, 0);
      camera.updateMatrixWorld();
      layoutFigure(w, h);

      buildStudio();
      const key = new THREE.DirectionalLight(0xffffff, 1.0); key.position.set(-2.5, 4, 4.5); scene.add(key);
      const back = new THREE.DirectionalLight(0xcfe2ff, 0.9); back.position.set(3, 2, -4); scene.add(back);
      buildBuddy();
    } catch {
      // No scene (no float render targets, a refused context): one more quiet no-op.
      if (renderer) renderer.dispose();
      renderer = scene = camera = buddy = rig = null;
      tints.length = 0;
      return false;
    }

    sizeObserver = new ResizeObserver(() => {
      if (!renderer) return;
      const cw = container.clientWidth, ch = container.clientHeight;
      if (!cw || !ch) return;
      renderer.setSize(cw, ch, false);
      camera.aspect = cw / ch; camera.updateProjectionMatrix();
      layoutFigure(cw, ch);
    });
    sizeObserver.observe(container);

    return true;
  }

  // ---------------------------------------------------------------------------
  // Lifecycle
  // ---------------------------------------------------------------------------
  async function appear({ deferForScroll = true, clearSpot = true } = {}) {
    if (destroyed) return;
    wireLifecycleListeners();
    if (document.hidden) { scheduleTimer = setTimeout(appear, 8000); return; }
    // A summoned cheer belongs to the moment the reader stopped, so it retries
    // as soon as the scroll can have settled.
    if (deferForScroll && now() - lastScrollT < 1500) { scheduleTimer = setTimeout(appear, summoned ? 1500 : 6000); return; }
    const ok = await ensureScene();
    if (!ok || destroyed) return; // give up quietly - no retries, no noise
    if (state !== 'hidden') return; // a summon and a scheduled appearance raced
    container.style.display = 'block';
    if (stage) stage.prepare();
    // Guard 2 on wide screens: the configured corner can sit over the page
    // (the home page's right rail). Skip this appearance rather than cover
    // text or a control; the next one tests the spot again.
    if (clearSpot && stage && needsClearSpot({
      viewportWidth: document.documentElement.clientWidth,
      floating,
      storedHome: stage.hasHome,
      placementKind: stage.placement.kind,
    }) && cornerCoversContent(container, opts)) {
      container.style.display = 'none'; // set and cleared in one task: never painted
      summoned = null;
      if (opts.autostart) scheduleNext();
      return;
    }
    applyPalette();
    dwell = rand(opts.dwellMin, opts.dwellMax);
    setState('entering');
    blinkAt = now() + rand(1500, 4000);
    startLoop();
  }

  // The perch scrolled away: no exit animation for a buddy nobody can see.
  function vanish() {
    container.style.display = 'none';
    stopLoop(); setState('hidden');
    if (opts.autostart) scheduleNext();
  }

  function setState(s) {
    state = s; stateAt = now();
    if (s === 'hidden') summoned = null;
  }

  function scheduleNext() {
    clearTimeout(scheduleTimer);
    if (!destroyed) scheduleTimer = setTimeout(appear, rand(opts.gapMin, opts.gapMax));
  }

  function startLoop() { if (!raf && !destroyed) { lastFrame = 0; raf = requestAnimationFrame(tick); } }
  function stopLoop() { if (raf) { cancelAnimationFrame(raf); raf = 0; } }

  function onPoke(pointerType) {
    if (!onScreen()) return;
    cheer();
    showTip();
    report('poke', pointerType);
  }

  // Hop, happy eyes and a sparkle burst: a poke without its tip.
  function cheer() {
    const t = now();
    reactUntil = t + REACT_MS;
    hopAt = t;
    wobbleV += 2;
    spawnPop();
  }

  // Shows `text`, or a random tip. The bubble shifts to stay inside the
  // viewport and empties once faded, so it never widens the page.
  function showTip(text) {
    if (!text) {
      if (!TIPS.length) return;
      let i = Math.floor(Math.random() * TIPS.length);
      if (i === lastTip && TIPS.length > 1) i = (i + 1) % TIPS.length;
      lastTip = i;
      text = TIPS[i];
    }
    tip.textContent = text;
    const box = container.getBoundingClientRect(), vw = document.documentElement.clientWidth;
    const left = box.left + box.width / 2 - tip.offsetWidth / 2;
    const shift = Math.max(6 - left, 0) + Math.min(vw - 6 - (left + tip.offsetWidth), 0);
    const at = (scale) => `translate(calc(-50% + ${shift}px),-100%) scale(${scale})`;
    tip.style.opacity = '1';
    tip.style.transform = at(1);
    clearTimeout(tip._t);
    tip._t = setTimeout(() => {
      tip.style.opacity = '0';
      tip.style.transform = at(0.8);
      tip._t = setTimeout(() => { tip.textContent = ''; tip.style.transform = 'translate(-50%,-100%) scale(.8)'; }, 220);
    }, 2600);
  }

  // A poke bursts sparkles and soap bubbles out of the face.
  function spawnPop() {
    for (let i = 0; i < 8; i++) {
      const star = i % 2 === 0;
      const b = star ? new THREE.Sprite(rig.starMat.clone()) : new THREE.Mesh(rig.bubbleGeo, rig.bubbleMat.clone());
      if (star) b.material.rotation = rand(-0.4, 0.4);
      b.position.set(rand(-0.8, 0.8), rand(0, 0.7), rand(0.8, 1.15));
      b.userData = { star, size: star ? rand(0.2, 0.32) : rand(0.06, 0.12), vx: rand(-0.7, 0.7), vy: rand(0.9, 1.7), life: 1 };
      buddy.add(b); pop.push(b);
    }
  }

  function tick() {
    raf = 0;
    if (destroyed) return;
    const t = now();
    if (!lastFrame) lastFrame = t;
    const dt = Math.min((t - lastFrame) / 1000, 1 / 30);
    lastFrame = t;
    const ph = t / 1000;
    const carrying = g.kind === 'carrying';

    if (stage) {
      const moved = stage.frame(t);
      if (moved === 'offscreen') { vanish(); return; }
      if (moved === 'fell') react('fall');
      if (moved === 'landed') wobbleV -= 2.4;
    }
    const perched = !!stage && stage.placement.kind === 'perched';

    // Lifecycle: how far it has grown, and how far below the floor it still is.
    let grow = 1, sunk = 0;
    if (state === 'entering') {
      const k = Math.min((t - stateAt) / opts.enterMs, 1);
      grow = easeOutCubic(k);
      sunk = 1 - grow;
      if (k >= 1) {
        setState('idle'); wobbleV -= 1.6;
        if (summoned) { summoned(); summoned = null; }
      }
    } else if (state === 'leaving') {
      const k = Math.min((t - stateAt) / opts.leaveMs, 1);
      grow = 1 - easeInCubic(k);
      sunk = easeInCubic(k);
      if (k >= 1) {
        container.style.display = 'none';
        stopLoop(); setState('hidden');
        if (opts.autostart) scheduleNext();
        return;
      }
    } else if (state === 'idle') {
      const held = carrying || (opts.interactive && container.contains(document.activeElement));
      if (t - stateAt > dwell && !held) setState('leaving');
    }
    grow = Math.max(0.001, grow);

    const ease = (rate) => 1 - Math.exp(-dt * rate);
    joy += ((t < reactUntil ? 1 : 0) - joy) * ease(16);
    carry += ((carrying ? 1 : 0) - carry) * ease(14);
    alert += ((carrying || t < surpriseUntil ? 1 : 0) - alert) * ease(12);
    glow += ((focusInPerch ? 1 : 0) - glow) * ease(8);
    lean *= Math.exp(-dt * 3);
    if (!carrying) carryVX *= Math.exp(-dt * 8);
    const flash = Math.exp(-(t - flashAt) / 260);

    // A poke is a hop; the landing kicks the wobble spring.
    let hop = 0;
    if (hopAt) {
      const u = (t - hopAt) / HOP_MS;
      if (u < 1) hop = HOP_HEIGHT * 4 * u * (1 - u);
      else { hopAt = 0; wobbleV -= 2.4; }
    }

    // Jelly: a damped spring stretches the body up and squeezes it in (and back),
    // with the feet kept on the floor.
    wobbleV += (-190 * wobble - 9 * wobbleV) * dt;
    wobble += wobbleV * dt;
    // Held: it swings against the direction it is carried, on its own spring.
    const tiltTo = clamp(-carryVX / 1600, -0.5, 0.5) * carry;
    tiltV += (-120 * (tilt - tiltTo) - 11 * tiltV) * dt;
    tilt += tiltV * dt;
    const breathe = Math.sin(ph * 2.1) * 0.014;
    const tall = 1 + wobble + breathe, wide = 1 - wobble * 0.55 - breathe * 0.6;
    const lift = grow * (1 + carry * 0.08);
    buddy.scale.set(lift * wide, lift * tall, lift * wide);
    buddy.position.y = hop - sunk * 1.5 + Math.sin(ph * 1.6) * 0.025 - BODY.height * (1 - tall) + carry * 0.12;

    // Eyes follow a recent pointer, else wander (down at its perch); a scroll
    // pulls them its way; the head turns a little after them.
    const tracking = t - pointer.at < LOOK_HOLD_MS;
    const gazeX = tracking ? pointer.x : Math.sin(ph * 0.5) * (perched ? 0.2 : 0.4);
    const gazeY = (tracking ? pointer.y : perched ? -0.7 + Math.sin(ph * 0.37) * 0.1 : Math.sin(ph * 0.37) * 0.22) - lean * 0.6;
    const settle = ease(7);
    look.x += (clamp(gazeX, -1, 1) * (1 - joy) - look.x) * settle;
    look.y += (clamp(gazeY, -1, 1) * (1 - joy) - look.y) * settle;
    rig.eyeU.uLook.value.set(look.x, look.y);
    buddy.rotation.set(
      FACE_CAMERA - look.y * 0.14,
      Math.sin(ph * 0.7) * 0.08 + look.x * 0.3,
      Math.sin(ph * 1.1) * 0.045 - look.x * 0.05 + tilt,
    );

    // Blink (now and then twice); a poke swaps in the happy "^ ^" eyes.
    if (!blinking && t > blinkAt) blinking = t;
    let lid = 1;
    if (blinking) {
      const bk = (t - blinking) / 130;
      if (bk >= 1) {
        blinking = 0;
        if (extraBlinks > 0) { extraBlinks--; blinkAt = t + 120; } else {
          blinkAgain = !blinkAgain && Math.random() < 0.25;
          blinkAt = t + (blinkAgain ? 150 : rand(2200, 5200));
        }
      } else lid = Math.abs(Math.cos(bk * Math.PI));
    }
    const happy = sstep(0.25, 0.75, joy);
    const eyeWide = 1 + alert * 0.16;
    for (let i = 0; i < rig.eyes.length; i++) {
      const eye = rig.eyes[i], smile = rig.smiles[i];
      const open = lid * (1 - happy);
      eye.visible = happy <= 0.5 && open > 0.06;
      eye.scale.y = eye.userData.ry * eyeWide * Math.max(open, 0.06);
      smile.visible = happy > 0.5;
      smile.scale.setScalar(0.6 + 0.4 * happy);
    }
    rig.bodyU.uJoy.value = joy;
    for (const brow of rig.brows) brow.position.y = brow.userData.baseY + joy * 0.07 + alert * 0.08 + Math.sin(ph * 1.5) * 0.008;

    for (const arm of rig.arms) {
      const side = arm.userData.side;
      const up = Math.max(joy, carry * 0.6);
      arm.rotation.z = side * (up * (0.95 + Math.sin(ph * (carrying ? 12 : 20)) * 0.25) + Math.sin(ph * 1.9 + side) * 0.06);
      arm.position.x = side * (ARM_X + up * 0.05);
    }
    for (const foot of rig.feet) {
      const dangle = carry * (0.1 + Math.sin(ph * 9 + foot.position.x * 4) * 0.04);
      foot.position.y = foot.userData.baseY - hop * 0.2 - dangle;
    }

    // Antenna: sways, whips with the wobble and the carry swing; the bulb
    // brightens on a poke, while focus is in its perch, and flashes on a theme flip.
    rig.antenna.rotation.z = -0.06 + Math.sin(ph * 1.3) * 0.05 + clamp(wobbleV * 0.06 - tiltV * 0.08, -0.45, 0.45) - tilt * 0.8;
    const pulse = Math.sin(ph * 3) * 0.06;
    const shine = Math.max(joy, glow * 0.8, flash);
    rig.bulb.scale.setScalar(1 + pulse + shine * 0.22);
    rig.bulb.material.emissiveIntensity = 0.3 + shine * 0.45;
    rig.halo.scale.setScalar(0.5 + pulse + shine * 0.3);
    rig.halo.material.opacity = 0.6 + shine * 0.4;

    // Each bubble fades in by the feet, rises past one side, fades out overhead.
    for (const b of rig.bubbles) {
      const d = b.userData, u = (ph * d.speed + d.start) % 1;
      b.position.set(d.side * (d.x + Math.sin(ph * 1.3 + d.sway) * 0.05), -0.8 + u * 2.3, 0.55);
      b.material.uniforms.uOpacity.value = Math.sin(u * Math.PI);
    }

    for (let i = pop.length - 1; i >= 0; i--) {
      const b = pop[i], d = b.userData;
      d.life -= dt * 1.3;
      if (d.life <= 0) { buddy.remove(b); b.material.dispose(); pop.splice(i, 1); continue; }
      b.position.x += d.vx * dt;
      b.position.y += d.vy * dt;
      b.scale.setScalar(d.size * (0.5 + 0.5 * d.life));
      const fade = Math.min(1, d.life * 2);
      if (d.star) b.material.opacity = fade; else b.material.uniforms.uOpacity.value = fade;
    }

    // Off the ground while held, so the contact shadow fades.
    rig.shadow.scale.set(grow * (2.2 - hop * 0.8), grow * (1.05 - hop * 0.4), 1);
    rig.shadow.material.uniforms.uOpacity.value = (0.36 - hop * 0.4) * (1 - sunk) * (1 - carry);

    renderer.render(scene, camera);
    if (state !== 'hidden' && !document.hidden) raf = requestAnimationFrame(tick);
  }

  // ---------------------------------------------------------------------------
  // Public instance API
  // ---------------------------------------------------------------------------
  function start() {
    if (started || destroyed) return api;
    if (opts.respectReducedMotion && REDUCED_MOTION) return api;
    if (opts.dismissible && isDismissed()) return api;
    started = true;
    wireLifecycleListeners();
    const boot = () => { if (!destroyed) scheduleTimer = setTimeout(appear, rand(opts.firstDelayMin, opts.firstDelayMax)); };
    if ('requestIdleCallback' in window) requestIdleCallback(boot, { timeout: 3000 });
    else setTimeout(boot, 1500);
    return api;
  }

  function stop() { clearTimeout(scheduleTimer); stopLoop(); return api; }

  function destroy() {
    if (destroyed) return;
    destroyed = true;
    clearTimeout(scheduleTimer); clearTimeout(peekTimer); clearTimeout(keyDropTimer); stopLoop();
    document.removeEventListener('keydown', onCarryKey, true);
    for (const off of listeners) off();
    listeners = [];
    if (stage) stage.destroy();
    if (themeObserver) themeObserver.disconnect();
    if (sizeObserver) sizeObserver.disconnect();
    if (scene) scene.traverse((o) => {
      if (o.geometry) o.geometry.dispose();
      const m = o.material; if (m) (Array.isArray(m) ? m : [m]).forEach((x) => x.dispose());
    });
    if (rig) for (const res of [rig.haloTex, rig.starTex, rig.bubbleMat, rig.starMat, envTarget]) res.dispose();
    if (renderer) { renderer.dispose(); if (renderer.forceContextLoss) renderer.forceContextLoss(); }
    if (container && container.parentNode) container.parentNode.removeChild(container);
    renderer = scene = camera = buddy = rig = envTarget = container = canvas = hit = stage = null;
    pop = [];
  }

  const api = {
    /** Force the mascot to appear right now (ignores reduced-motion/dismissal). */
    appearNow: () => { appear({ deferForScroll: false, clearSpot: false }); return api; },
    /** Begin auto-scheduling random appearances (respects reduced-motion + dismissal). */
    start,
    /** Cancel the schedule and park the render loop (keeps the scene for reuse). */
    stop,
    /** Gracefully retreat off-screen if currently visible. */
    hide: () => { if ((state === 'idle' || state === 'entering') && g.kind !== 'carrying') setState('leaving'); return api; },
    /** Tear everything down: DOM, GPU resources, listeners. */
    destroy,
    /** Current lifecycle state: 'hidden' | 'entering' | 'idle' | 'leaving'. */
    getState: () => state,
    /** Where the floating buddy stands: 'home' | 'carried' | 'perched' (null for anchored instances). */
    getPlacement: () => (stage ? stage.placement.kind : null),
    /** The root container element (or null before first appearance / after destroy). */
    get el() { return container; },
    options: opts,
  };

  on(document, REACT_EVENT, onReact);
  if (opts.autostart) start();
  return api;
}

export default createBubbleBuddy;

// ---------------------------------------------------------------------------
// Convenience layer: global handle + declarative/auto mounting
// ---------------------------------------------------------------------------
function readDataOpts(el) {
  const d = el.dataset, o = {};
  if (d.position) o.position = d.position;
  if (d.width) o.width = +d.width;
  if (d.height) o.height = +d.height;
  if (d.offsetX) o.offsetX = +d.offsetX;
  if (d.offsetY) o.offsetY = +d.offsetY;
  if (d.zIndex) o.zIndex = +d.zIndex;
  if (d.interactive !== undefined) o.interactive = d.interactive !== 'false';
  if (d.autostart) o.autostart = d.autostart !== 'false';
  if (d.dismissible) o.dismissible = d.dismissible !== 'false';
  if (d.storageKey) o.storageKey = d.storageKey;
  if (d.firstDelay) { o.firstDelayMin = o.firstDelayMax = +d.firstDelay; }
  if (d.gapMin) o.gapMin = +d.gapMin;
  if (d.gapMax) o.gapMax = +d.gapMax;
  if (d.dwellMin) o.dwellMin = +d.dwellMin;
  if (d.dwellMax) o.dwellMax = +d.dwellMax;
  if (d.ariaLabel) o.ariaLabel = d.ariaLabel;
  if (d.tips) o.tips = d.tips.split('|').map((s) => s.trim()).filter(Boolean);
  return o;
}

// Small-viewport drop-in default: a 150px buddy crowds a 320-640px reading
// column, so scale it down. It stays interactive: only its body takes touches,
// so a scroll that starts beside it still scrolls the page. Readers who sized
// their mascot explicitly keep exactly what they asked for.
const MOBILE_BUDDY_DEFAULTS = {
  width: 92,
  height: 114,
  // Larger corner offsets than desktop, including the safe-area constants so
  // home-indicator / notch hardware never clip the buddy.
  offsetX: 'calc(20px + env(safe-area-inset-right, 0px))',
  offsetY: 'calc(28px + env(safe-area-inset-bottom, 0px))',
};

function autoMount() {
  if (window.__bubbleBuddyMounted) return;
  window.__bubbleBuddyMounted = true;
  const instances = [];
  const anchors = document.querySelectorAll('[data-bubble-buddy]');
  if (anchors.length) {
    // Place a mascot inside each anchor element (fills its box by default).
    anchors.forEach((el) => {
      const o = readDataOpts(el);
      o.mount = el;
      if (!o.position) o.position = 'fill';
      instances.push(createBubbleBuddy(o));
    });
  } else if (window.BubbleBuddyConfig !== false) {
    // No anchors → the classic single floating mascot (configurable / opt-out).
    const cfg = Object.assign({}, window.BubbleBuddyConfig || {});
    if (matchMedia('(max-width: 640px)').matches && cfg.width === undefined && cfg.height === undefined) {
      Object.assign(cfg, MOBILE_BUDDY_DEFAULTS);
    }
    instances.push(createBubbleBuddy(cfg));
  }
  window.BubbleBuddy.instances = instances;
}

if (typeof window !== 'undefined') {
  window.BubbleBuddy = window.BubbleBuddy || {};
  window.BubbleBuddy.create = createBubbleBuddy;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', autoMount);
  else autoMount();
}
