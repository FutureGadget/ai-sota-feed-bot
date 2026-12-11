# Mascot (Bubble Buddy)

Bubble Buddy is the decorative 3D character that appears now and then in a
corner of every page. The reader can pick it up and put it down. Where it
stands can be a page component, and it reacts to that component. Code:
`web/mascot/` (`mascot.js`, `placement.js`, `stage.js`); usage:
`web/mascot/README.md`.

## Placement

The floating buddy is in one of three placements:

- **Home.** Fixed to the viewport at the spot the reader chose, or at the
  configured corner when they chose none.
- **Carried.** Under the reader's pointer.
- **Perched.** Feet on the top edge of a component, at the horizontal spot
  where it was dropped.

Anchored instances (`[data-bubble-buddy]`, `mount`, `fill`) never move; the
page owns their placement.

### Home

A drop on anything that is not a component stores a Home in localStorage
`bubbleBuddyHome`: `{"v":1,"edgeX":"left"|"right","x":px,"edgeY":"top"|"bottom","y":px}`,
measured from the nearest viewport edges. Every page uses it, on every later
visit. A value that does not parse is ignored and the corner applies. The
buddy is anchored horizontally with `left` only, never `right` (the
2026-06-22 iOS gutter rule), and clamped inside the viewport and its safe-area
insets with CSS, so a resize needs no script. The key stays on the device
(`web/reader-transfer.js` `NOT_TRANSFERRED`).

### Perch

While the reader carries the buddy, the innermost eligible component whose top
edge is up to 40px above its feet gets a ring in the accent color, with that
component's corner radius. The ring is the mascot's own element; the
component's styles and classes are never touched. On release the buddy hops in
an arc onto that edge and lands with a wobble.

A component is eligible when all of these hold:

- it matches the `perch` selector (`article`, `section`, `aside`, `details`,
  `figure`, `table`, `nav`, `header`, `footer`, `form`, `button`,
  `[role="button"]`, `input`, `select`, `textarea`, `img`, `video`, `h1`,
  `h2`, `li`, `.card`, `[data-buddy-perch]`); links and `h3` are left out
  because a feed headline is an `h3` link inside its story row;
- it is at least 48px wide and 24px tall, and at most half the viewport area;
- its top edge is in the viewport, with room for at least three quarters of the
  seated buddy;
- it is not inside a `dialog`, a popover or the mascot.

A drop over the middle of a long card is a Home, not a perch, so the reader can
park the buddy over the feed.

While perched:

- It rides the page: `position: absolute` in document coordinates for a
  normal component, `position: fixed` when the component or an ancestor is
  fixed or sticky. Each frame on screen it re-reads the component's box and
  corrects any drift from a layout shift above it.
- It looks down at the component while the reader's pointer is idle.
- Pressing the component makes it bounce. Focus inside the component brightens
  its antenna bulb; typing in it gives a small bob, at most one every 160ms.
  These listeners are passive and never cancel or stop the page's events.
- When the component is removed, hidden or collapsed, it falls back home with a
  surprised face.
- When the seat scrolls out of view the appearance ends without an exit
  animation. The next appearance comes up at the perch when its seat is in
  view, else at Home, and the perch is forgotten. A perch is not stored across
  page loads.

## Gestures

| From | Event | Result |
| --- | --- | --- |
| rest | press on the body | pressed |
| pressed | release | poke (hop, grin, sparkles, a tip) |
| pressed | move over 5px (mouse, pen) or 10px (touch) | carrying |
| carrying | move | follows the pointer, ring on the target |
| carrying | release | drop: perch or Home |
| carrying | pointercancel | Home where it is |
| carrying | Escape | back to the placement it was picked up from |

Mouse, touch and pen share one path (Pointer Events with pointer capture). A
press while it enters or idles works; a press while it leaves or is hidden is
ignored. Carried, it scales up slightly, its shadow fades, its feet dangle, it
swings with the horizontal velocity, its antenna whips, and its eyes widen.

Keyboard, on the focused buddy: Enter or Space pokes; the arrow keys move it
24px (Shift: 96px) and store that Home; the Home key clears the stored Home and
returns it to the corner. The focus ring uses `var(--accent)`.

The dismiss `×` hides it for the session (sessionStorage `bubbleBuddy`). With a
fine pointer it shows on hover or focus; on touch it shows for 4 seconds after
a tap or a drop. Its tap area is 32px around a 20px button.

## Ambient reactions

Only while the buddy is on screen; none brings it on screen:

- theme flip: a double blink, a bulb flash and a tip of 🌙 (dark) or ☀️ (light);
- page scroll: the jelly sways with the scroll speed and the gaze leans the
  scroll's way;
- perch press, focus, typing and fall, as above.

New reactions use emoji or expression only. The site ships in several
languages and the mascot has no dictionary.

## Page events

The page and the buddy talk through two `CustomEvent`s on `document`. The
module imports nothing from the page; the names are exported from `mascot.js`
as `REACT_EVENT` and `USAGE_EVENT`.

### `bubblebuddy:react` (page to buddy)

`detail: { name, summon }`. `name` picks an entry of the public reaction
table; today it has one, `cheer`: the poke's hop, happy eyes and sparkle
burst, with no tip. An unknown name or a malformed detail is ignored. Every
instance listens, floating or anchored.

- Without `summon`, it plays only while the buddy is on screen.
- With `summon: true`, a buddy that is on screen cheers; one that is leaving
  stays and cheers; a hidden one appears and cheers once it is idle. A summon
  does nothing on an instance that was never started (so never under
  `prefers-reduced-motion`), after the reader dismissed it this session, or
  after `destroy()`. It waits out a recent scroll like a scheduled
  appearance. It replaces the pending scheduled appearance; after the
  summoned one leaves, the normal gap applies, so the buddy appears no more
  often than without it.

The home page (`ui/templates/index.html`, `buddyReact`) sends two:

- saving a story (not unsaving): `cheer`, no summon;
- the first time the Brief's "caught up" line (`endMarkerHtml`, marked
  `data-brief-end`) is fully in the viewport: `cheer` with `summon: true`,
  once per page load. The "showing N of M" marker does not count.

### `bubblebuddy` (buddy to page)

`detail: { type, placement, pointerType, perch }`, for three reader actions:

| `type` | When |
| --- | --- |
| `poke` | a tap, Enter or Space on the buddy |
| `drop` | the reader put it down after a carry; a run of arrow-key or Home-key moves is one `drop` with `pointerType: 'keyboard'`, sent 800ms after the keys go quiet |
| `dismiss` | the reader pressed the `×` |

`placement` is `'home'`, `'perched'`, or null for an anchored instance.
`pointerType` is `'mouse'`, `'touch'`, `'pen'` or `'keyboard'`. `perch` is
the lowercase tag name of the component it sits on while perched, else null;
no text or id from the page is ever included. Appearances, reactions, an
Escape revert and a pointercancel send nothing. A listener that throws never
reaches the buddy.

`web/posthog-client.js` sends them as `mascot_poke`, `mascot_drop` and
`mascot_dismiss` with `placement`, `pointer_type`, `perch` and `path`
(`docs/how-to/posthog-setup-and-dashboard.md`).

## Reading guards

1. Only a transparent button over the body takes pointer input. The canvas and
   the rest of the box are `pointer-events: none`, so a scroll or tap beside
   the body reaches the page.
2. It never moves onto content by itself. It appears only at Home or where the
   reader put it, on its own schedule or when the page marks the end of the
   Brief (`summon`, above). On a screen 641px wide or wider, an appearance at
   the configured corner (no stored Home, not perched) first tests a 4×5 grid
   of points inside the box. If any point is over a control (link, button,
   field, summary, label), media, or a text node's own line box, that
   appearance is skipped and the next one is scheduled after the normal gap.
   A summon skipped this way is dropped. The reader's own Home and perch are
   never tested, and `appearNow()` skips the test. Phones keep the corner as
   it is: at 92×114 there is rarely a clear spot, and the corner sits below
   the last line the reader is on.
3. Moving it changes nothing about how often it appears: appearances stay as
   short and as rare as before, and `×` still hides it for the session. It
   does not leave while carried or while it has keyboard focus; after a drop
   its stay restarts.
4. No layout shift, no change to the page's styles, no horizontal overflow: the
   seat and the tip are clamped inside the document width.
5. `prefers-reduced-motion` still skips it entirely.
6. The render loop, and every per-frame perch read, runs only while it is on
   screen.
7. Any failure is a silent no-op: storage is wrapped, the stored Home is parsed
   at the boundary, and a missing perch sends it home.

## Mobile

The drop-in buddy below 640px is 92×114 with safe-area offsets and is
interactive and draggable. The body button has `touch-action: none`, so a drag
on the body moves the buddy and does not scroll; the button covers the body
only, so a scroll that starts anywhere else scrolls the page.
