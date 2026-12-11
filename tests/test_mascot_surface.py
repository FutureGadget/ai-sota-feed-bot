from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MASCOT = ROOT / "web" / "mascot"


class MascotSurfaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.source = (MASCOT / "mascot.js").read_text(encoding="utf-8")
        cls.stage = (MASCOT / "stage.js").read_text(encoding="utf-8")

    def test_only_the_hit_button_takes_pointer_input(self) -> None:
        self.assertIn("['pointer-events:none', 'display:none'", self.source)
        self.assertIn("canvas.style.cssText = 'width:100%;height:100%;display:block;pointer-events:none';", self.source)
        hit = self.source[self.source.index("function buildHit()"):self.source.index("function stayOnScreen()")]
        self.assertIn("hit = document.createElement('button');", hit)
        self.assertIn("'pointer-events:auto'", hit)
        self.assertIn("`touch-action:${draggable ? 'none' : 'manipulation'}`", hit)
        self.assertIn("'border-radius:50%'", hit)
        self.assertIn("setPointerCapture", self.source)
        self.assertNotIn("HOVER_INTENT", self.source)

    def test_mobile_drop_in_default_stays_interactive(self) -> None:
        mount = self.source[self.source.index("function autoMount()"):]
        self.assertIn("Object.assign(cfg, MOBILE_BUDDY_DEFAULTS);", mount)
        self.assertNotIn("interactive: false", mount)

    def test_the_floating_buddy_is_never_anchored_with_right(self) -> None:
        # The only write to `right` is the reset to 'auto'.
        self.assertEqual(len(re.findall(r"\.right\s*=", self.stage)), 1)
        self.assertIn("s.left = s.top = s.right = s.bottom = 'auto';", self.stage)
        self.assertIn("calc(100% - ${opts.width}px - ${cssLen(opts.offsetX)})", self.stage)
        self.assertIn("calc(100% - ${w}px - ${home.x}px)", self.stage)

    def test_keyboard_pokes_moves_and_resets(self) -> None:
        keys = self.source[self.source.index("function onHitKey(e)"):]
        self.assertIn("e.key === 'Enter' || e.key === ' '", keys)
        self.assertIn("stage.nudge(arrow[0] * step, arrow[1] * step);", keys)
        self.assertIn("e.key === 'Home'", keys)
        self.assertIn("const KEY_STEP = 24, KEY_STEP_BIG = 96;", self.source)
        self.assertIn("Arrow keys move it, Home puts it back in the corner.", self.source)

    def test_no_auto_leave_while_carried_or_focused(self) -> None:
        self.assertIn("const held = carrying || (opts.interactive && container.contains(document.activeElement));", self.source)
        self.assertIn("if (t - stateAt > dwell && !held) setState('leaving');", self.source)
        self.assertIn("container.addEventListener('focusin', stayOnScreen);", self.source)

    def test_perch_listeners_are_passive_and_never_cancel_the_page(self) -> None:
        listen = self.stage[self.stage.index("function listen(el)"):self.stage.index("function stopListening()")]
        self.assertIn("const o = { passive: true };", listen)
        self.assertNotIn("preventDefault", listen)
        self.assertNotIn("stopPropagation", listen)

    def test_scroll_lifecycle_is_wired_before_the_first_appearance(self) -> None:
        start_at = self.source.index("function start()")
        wire_at = self.source.index("wireLifecycleListeners();", start_at)
        boot_at = self.source.index("const boot =", start_at)
        self.assertLess(wire_at, boot_at)

    def test_appear_now_bypasses_scroll_deferral(self) -> None:
        self.assertIn("if (deferForScroll && now() - lastScrollT < 1500)", self.source)
        self.assertIn("appear({ deferForScroll: false, clearSpot: false });", self.source)

    def test_a_corner_over_content_skips_the_appearance(self) -> None:
        # At 1280px the default corner sat over the home page's right rail.
        appear = self.source.split("async function appear(", 1)[1].split("\n  }\n", 1)[0]
        guard = appear.index("cornerCoversContent(container, opts)")
        self.assertLess(appear.index("stage.prepare();"), guard)
        self.assertLess(guard, appear.index("setState('entering');"))
        skip = appear[guard:].split("return;", 1)[0]
        self.assertIn("container.style.display = 'none';", skip)
        self.assertIn("summoned = null;", skip)
        self.assertIn("if (opts.autostart) scheduleNext();", skip)
        # Only the configured corner is tested, never the reader's own spot.
        self.assertIn("storedHome: stage.hasHome", appear)
        self.assertIn("placementKind: stage.placement.kind", appear)
        # The probe ignores the buddy's own box and reads text line boxes.
        self.assertIn("!ignore.contains(n)", self.stage)
        self.assertIn("range.getClientRects()", self.stage)

    def test_new_reactions_say_no_english(self) -> None:
        reactions = self.source[self.source.index("const REACTIONS = {"):self.source.index("function react(name, arg)")]
        self.assertEqual(re.findall(r"showTip\(([^)]*)\)", reactions), ["dark ? '🌙' : '☀️'"])

    def test_both_themes_define_exactly_the_colors_the_character_uses(self) -> None:
        start = self.source.index("function palette()")
        body = self.source[start:self.source.index("return opts.colors", start)]
        dark, light = (set(re.findall(r"(\w+): 0x", half)) for half in body.split("\n      : "))
        scene = self.source[self.source.index("function buildBuddy()"):self.source.index("function wireLifecycleListeners()")]
        used = set(re.findall(r"\bp\.(\w+)\)", scene))
        self.assertEqual(dark, light)
        self.assertEqual(used, light)

    def test_page_event_contracts(self) -> None:
        self.assertIn("export const REACT_EVENT = 'bubblebuddy:react';", self.source)
        self.assertIn("export const USAGE_EVENT = 'bubblebuddy';", self.source)
        self.assertIn("const PAGE_REACTIONS = { cheer };", self.source)
        self.assertEqual(set(re.findall(r"report\('(\w+)'", self.source)), {"poke", "drop", "dismiss"})
        self.assertIn("on(document, REACT_EVENT, onReact);", self.source)

    def test_a_summon_respects_start_and_dismissal(self) -> None:
        react = self.source[self.source.index("function onReact(e)"):self.source.index("const REACTIONS = {")]
        guard = react.index("if (!started || destroyed || (opts.dismissible && isDismissed())) return;")
        self.assertLess(guard, react.index("appear();"))
        self.assertNotIn("deferForScroll: false", react)

    def test_no_em_dash_in_the_mascot(self) -> None:
        for path in MASCOT.glob("*.*"):
            self.assertNotIn("—", path.read_text(encoding="utf-8"), path.name)


if __name__ == "__main__":
    unittest.main()
