# Bubble Buddy - portable 3D mascot

A self-contained, dependency-light WebGL (Three.js) mascot: a cute-and-intelligent
bespectacled blue bubble that hops in at random, wobbles like jelly, watches the
pointer, and tucks away. A poke makes it hop, grin, wave and burst sparkles.
The floating buddy can be picked up and put down anywhere, or on a page
component, where it sits and reacts to it. Decorative and defensive: any
failure (no WebGL or a missing local asset) silently no-ops.

Files:

- `mascot.js` is the character, the scene, the appearance lifecycle and the public API.
- `placement.js` is the pure placement model: the stored Home parser, the gesture
  reducer, the perch pick and the seat math. No DOM; `tests/test_mascot_placement.mjs`
  runs it in Node.
- `stage.js` is its DOM side: it applies a placement to the floating container,
  finds perch candidates, draws the drop-target ring and keeps a perched buddy on its seat.
- `vendor/three.module.min.js` is the pinned, self-hosted Three.js runtime.

The behavior contract is `docs/product-specs/mascot.md`. Three usage modes:

## 1. Drop-in (default floating mascot)

```html
<script type="module" src="/mascot/mascot.js"></script>
```

A single mascot floats in the bottom-right corner. Configure or disable it with a
global set **before** the module runs:

```html
<script>window.BubbleBuddyConfig = { position: 'bottom-left', width: 120 };</script>
<script>window.BubbleBuddyConfig = false;</script> <!-- no auto mascot -->
```

> On viewports ≤640px, the drop-in mascot scales down to 92×114 with larger
> safe-area-aware corner offsets. It stays interactive and draggable: only the
> body takes touches, so a scroll that starts beside it scrolls the page. Set
> `width`/`height` explicitly (or use an anchor) to opt out of this default.

### Moving it

Only the floating drop-in buddy (mounted to `body`, a corner `position`) moves.
Anchored and `mount`ed instances stay where the page put them.

- Press and drag the body with a mouse, a finger or a pen. A press that moves
  less than 5px (10px for touch) is a poke.
- Drop it on empty space: it stays there, on every page and every later visit
  (localStorage `homeKey`, default `bubbleBuddyHome`).
- Drop it with its feet near the top edge of a component (a story row, a card, the
  rail): a ring marks the component while you carry it, and on release it hops
  onto that edge. It rides the page with the component, looks down at it,
  bounces when you press the component, brightens its antenna while focus is
  inside it and bobs as you type in it. If the component goes away it falls back
  home. A perch lasts for the page view only.
- Escape while carrying puts it back where it was picked up.

Keyboard, on the focused buddy: Enter or Space pokes, the arrow keys move it 24px
(Shift: 96px) and store that spot, Home returns it to the configured corner.

On a screen 641px wide or wider, a scheduled appearance at the configured corner
(no stored Home, not perched) is skipped when text or a control lies under the
box; the next appearance tests the spot again. The reader's own Home and perch
are never tested, and `appearNow()` skips the test. See
`docs/product-specs/mascot.md`, reading guard 2.

> On this site the module is lazy-loaded on idle via a small `<script type="module">`
> in each page's footer (and in `pipeline/render_static_pages.py` for generated pages),
> so it never touches initial load. See those snippets for the exact pattern.

## 2. Declarative - place it anywhere

Drop an anchor element wherever you want a mascot. Each `[data-bubble-buddy]` on the
page gets its own instance filling that box:

```html
<div data-bubble-buddy style="width:160px;height:200px"></div>

<div data-bubble-buddy
     data-position="top-right" data-width="120" data-height="150"
     data-tips="Hi there|Welcome back|Need a hand?"
     data-dismissible="false"></div>
```

Supported `data-*` attributes: `position`, `width`, `height`, `offset-x`, `offset-y`,
`z-index`, `interactive`, `autostart`, `dismissible`, `storage-key`, `first-delay`,
`gap-min`, `gap-max`, `dwell-min`, `dwell-max`, `tips` (`"a|b|c"`), `aria-label`.

If **any** anchor exists, the default floating mascot is **not** created - the page
fully controls placement.

## 3. Programmatic - full control

```js
import { createBubbleBuddy } from '/mascot/mascot.js';

const buddy = createBubbleBuddy({
  mount: '#hero',        // Element or CSS selector; default = document.body
  position: 'fill',      // 'fill' | bottom-right | bottom-left | top-right | top-left
  autostart: false,      // don't self-schedule; we'll drive it
  tips: ['You're all caught up ✨'],
  colors: { spark: '#ff5fa2' },   // partial palette override (any key)
});

buddy.appearNow();   // summon now (e.g. on a "caught up" event)
buddy.start();       // begin random auto-appearances
buddy.stop();        // cancel schedule, park the render loop
buddy.hide();        // retreat off-screen if visible
buddy.destroy();     // remove DOM + free GPU resources + listeners
buddy.getState();    // 'hidden' | 'entering' | 'idle' | 'leaving'
buddy.getPlacement(); // 'home' | 'carried' | 'perched' (null for anchored instances)
buddy.el;            // root container element (null before first appear / after destroy)
```

`window.BubbleBuddy.create(opts)` is the same factory for non-module pages, and
`window.BubbleBuddy.instances` holds the auto-mounted instances.

`appearNow()` bypasses the recent-scroll deferral used by scheduled appearances.
The first call still awaits the local Three.js module before it can paint.

## Page events

Two `CustomEvent`s on `document` connect the buddy to the page without either
importing the other. Their names are exported as `REACT_EVENT` and
`USAGE_EVENT`.

Ask for a reaction (every instance listens):

```js
document.dispatchEvent(new CustomEvent('bubblebuddy:react', {
  detail: { name: 'cheer', summon: true },
}));
```

`cheer` is the poke's hop, happy eyes and sparkles, without a tip; it is the
only public reaction, and other names are ignored. Without `summon` it plays
only while the buddy is on screen. With `summon: true` a hidden buddy appears
first, after any recent scroll settles, and cheers once it is idle; nothing
happens on an instance that was never started (reduced motion), was dismissed
this session, or was destroyed. A summon replaces the next scheduled
appearance and never adds one.

Listen for what the reader did:

```js
document.addEventListener('bubblebuddy', (e) => {
  const { type, placement, pointerType, perch } = e.detail;
  // type: 'poke' | 'drop' | 'dismiss'
  // placement: 'home' | 'perched' | null (anchored)
  // pointerType: 'mouse' | 'touch' | 'pen' | 'keyboard' | null (unknown)
  // perch: lowercase tag name of the component it sits on, else null
});
```

A run of arrow-key moves is one `drop`, 800ms after the keys go quiet.
Appearances, reactions, an Escape revert and a pointercancel send nothing.

## Options

| Option | Default | Notes |
|---|---|---|
| `mount` | `null` (→ `body`) | Element or selector to attach into. |
| `position` | `'bottom-right'` | Corner, or `'fill'` to fill the mount box. |
| `offsetX` / `offsetY` | `18` / `14` | px from the corner (any CSS length, e.g. a `calc()` with `env(safe-area-inset-*)`; ignored for `fill`). |
| `width` / `height` | `150` / `185` | px (ignored for `fill`). |
| `zIndex` | `60` | |
| `interactive` | `true` | A transparent button over the body takes pokes (pointer, Enter, Space), drags and the arrow keys, plus the dismiss ×. `false`: no button, no ×, `pointer-events: none` throughout - pure decoration; appearance timers unchanged. |
| `autostart` | `true` | Self-schedule random appearances. |
| `firstDelayMin/Max` | `7000` / `14000` | ms before first appearance. |
| `gapMin/Max` | `50000` / `110000` | ms quiet time between appearances. |
| `dwellMin/Max` | `6500` / `12000` | ms it lingers per appearance. |
| `tips` | brand lines | Speech-bubble lines shown on poke. |
| `dismissible` | `true` | Show the × and remember the opt-out. |
| `storageKey` | `'bubbleBuddy'` | sessionStorage key for the dismissal. |
| `respectReducedMotion` | `true` | Skip auto-start under `prefers-reduced-motion`. |
| `colors` | `null` | Partial palette override. Keys: `body`, `foot` (limbs and antenna stalk), `glow` (rim light), `blush`, `iris`, `pupil`, `mouth`, `tongue`, `brow`, `frame` (glasses), `spark` (antenna bulb and sparkles), `bubble`, `shadow`. |
| `threeUrl` | self-hosted `/mascot/vendor/three.module.min.js` (pinned r161) | Where to import Three.js from. |
| `ariaLabel` | `'Bubble, the mascot'` | Name in the hit button's a11y label. |
| `draggable` | `true` | Pick it up and put it down. Takes effect only when `interactive` and floating. |
| `perch` | component selector | CSS selector of what it can sit on (`article`, `section`, `aside`, `details`, `li`, `h1`, `h2`, form controls, `[data-buddy-perch]`, ...), or `false` to never perch. Components under 48×24px, over half the viewport, or inside a `dialog` or popover never count. |
| `homeKey` | `'bubbleBuddyHome'` | localStorage key for where the reader put it. |

## Performance & behavior

- The pinned Three.js module (~675 KB raw, ~168 KB gzip) is imported **once,
  shared across instances**, only on the first appearance - zero cost on initial
  page load.
- The first appearance also builds the scene once: the geometry, the shaders, and a
  small studio environment map that gives the body its reflections. No model or
  texture file is downloaded; everything is generated in code.
- The render loop runs only while a mascot is on screen; parked (no rAF/GPU) between
  appearances and while the tab is hidden.
- With a fine pointer, an interactive mascot's eyes and head follow the cursor while
  it is on screen. Any tap or click glances its eyes at that spot for a few seconds.
- Only the hit button over the body takes pointer input (`touch-action: none` on a
  draggable buddy). The canvas and the rest of its box are `pointer-events: none`.
- On screen it also reacts to the page: a theme flip gets a double blink, a bulb
  flash and a 🌙 or ☀️; a scroll sways the jelly and pulls its gaze along. New
  reactions use emoji or expression only, never an English sentence.
- A perched buddy is `position: absolute` in document coordinates (native scroll,
  no lag), or `fixed` on a fixed or sticky component. Each frame on screen it
  re-reads the component's box and corrects drift. It never widens the page.
- Fixed/absolute overlay added post-load → no layout shift (CLS).
- Theme-aware: re-tints live when `document.documentElement[data-theme]` changes.
- Multiple instances are fine (each owns its own WebGL context - keep it to a few;
  browsers cap concurrent contexts).
