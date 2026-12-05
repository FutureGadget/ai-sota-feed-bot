"""Web Push wiring that only the build and the Worker connect.

The behavior lives in web/push.js (tests/test_push_client.mjs), web/sw.js
(tests/test_sw_push.mjs), api/push.js (tests/test_push_api.mjs) and
pipeline/push_notify.py (tests/test_push_notify.py). These pin the joints.
"""

from __future__ import annotations

import json
import re
import unittest

from pipeline import locales, render_home

ROOT = render_home.ROOT


def page_strings(code: str) -> dict[str, str]:
    html = render_home.output_path(code).read_text(encoding="utf-8")
    match = re.search(r"window\.UI\s*=\s*(\{.*?\n    \});", html, re.S)
    assert match, f"{code} home page has no window.UI"
    return json.loads(match.group(1))["strings"]


class PushWiringTest(unittest.TestCase):
    def test_every_language_page_carries_the_lazy_modules_text(self) -> None:
        module = (ROOT / "web" / "push.js").read_text(encoding="utf-8")
        keys = set(re.findall(r"""\btr\(\s*["']([\w.]+)["']""", module))
        self.assertIn("push.cardTitle", keys)
        for code in locales.LOCALES:
            strings = page_strings(code)
            for key in sorted(keys):
                self.assertIn(key, strings, f"{code} home page lacks {key}")

    def test_notification_text_is_translated(self) -> None:
        english = locales.ui(locales.DEFAULT)
        for code in locales.others(locales.DEFAULT):
            for key in ("push.noteFront", "push.noteDaily", "push.cardTitle", "push.needsApp"):
                self.assertNotEqual(locales.ui(code)[key], english[key], f"{code} {key} is untranslated")

    def test_the_module_is_a_lazy_script_of_the_chrome(self) -> None:
        self.assertIn("push.js", render_home.LAZY_SCRIPTS["/site-chrome.js"])

    def test_the_push_storage_keys_stay_on_this_device(self) -> None:
        module = (ROOT / "web" / "reader-transfer.js").read_text(encoding="utf-8")
        not_transferred = module.split("export const NOT_TRANSFERRED = {", 1)[1].split("\n};", 1)[0]
        for key in ("ai_feed_push_v1", "ai_feed_push_card_dismissed_v1"):
            self.assertRegex(not_transferred, rf"(?m)^  {key}:")

    def test_the_worker_routes_posts_to_the_bucket(self) -> None:
        worker = (ROOT / "worker" / "src" / "index.js").read_text(encoding="utf-8")
        self.assertIn("pathname === '/api/push'", worker)
        self.assertIn("pushPOST(request, { bucket: env.DATA, limiter: env.PUSH_LIMITER })", worker)
        wrangler = (ROOT / "worker" / "wrangler.jsonc").read_text(encoding="utf-8")
        self.assertIn('"name": "PUSH_LIMITER"', wrangler)
        # Empty keeps push off; otherwise it must be an uncompressed P-256 point,
        # base64url (65 bytes, 87 characters, starting with 0x04 -> "B").
        self.assertRegex(wrangler, r'"VAPID_PUBLIC_KEY": "(|B[A-Za-z0-9_-]{86})"')


if __name__ == "__main__":
    unittest.main()
