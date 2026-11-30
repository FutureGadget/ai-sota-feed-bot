"""Moving Korean readers from their segment onto Korean topics in the default
segment: every reader gets exactly the emails they got before, and rollback
restores their original choices."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "publish"))

import resend_topics  # noqa: E402

SHARED = {"daily": "t-daily", "weekly": "t-weekly"}
OWN = {"daily": "t-daily-ko", "weekly": "t-weekly-ko"}
GENERAL, KO = "seg-general", "seg-ko"


def world():
    """Readers: segment membership and topic choices, as Resend holds them."""
    return {
        "en1": {"segments": {GENERAL}, "topics": {"t-daily": "opt_in", "t-weekly": "opt_in"}},
        "en-weekly": {"segments": {GENERAL}, "topics": {"t-daily": "opt_out", "t-weekly": "opt_in"}},
        "ko1": {"segments": {KO}, "topics": {"t-daily": "opt_in", "t-weekly": "opt_in"}},
        "ko-weekly": {"segments": {KO}, "topics": {"t-daily": "opt_out", "t-weekly": "opt_in"}},
        "ko-no-choice": {"segments": {KO}, "topics": {}},
        "both": {"segments": {GENERAL, KO}, "topics": {"t-daily": "opt_in", "t-weekly": "opt_in"}},
        "ko-gone": {"segments": {KO}, "topics": {"t-daily": "opt_in"}, "unsubscribed": True},
    }


def receives(w, segment, topic):
    """Resend's rule: in the segment, not unsubscribed, not opted out of the topic."""
    return {cid for cid, c in w.items()
            if segment in c["segments"] and not c.get("unsubscribed") and c["topics"].get(topic) != "opt_out"}


def sends_before(w):
    return {(ed, kind): receives(w, seg, SHARED[kind])
            for ed, seg in (("en", GENERAL), ("ko", KO)) for kind in ("daily", "weekly")}


def sends_after(w):
    out = {}
    for kind in ("daily", "weekly"):
        out[("en", kind)] = receives(w, GENERAL, SHARED[kind])
        # The Korean topics default to opt_out, and the reconcile stores that.
        out[("ko", kind)] = {c for c in receives(w, GENERAL, OWN[kind]) if w[c]["topics"].get(OWN[kind]) == "opt_in"}
    return out


def apply(w, steps):
    for s in steps:
        c = w[s["id"]]
        c["topics"].update(s["topics"])
        if s.get("join_default"):
            c["segments"].add(GENERAL)
        if s.get("leave_default"):
            c["segments"].discard(GENERAL)
        if s.get("mark"):
            c["mark"] = s["mark"]


def contacts(w, segment):
    return [{"id": cid, "unsubscribed": c.get("unsubscribed", False)} for cid, c in w.items() if segment in c["segments"]]


class MigrationTest(unittest.TestCase):
    def migrate(self, w):
        current = {cid: dict(c["topics"]) for cid, c in w.items()}
        default_ids = {cid for cid, c in w.items() if GENERAL in c["segments"]}
        steps = resend_topics.plan_segment_to_topics("ko", contacts(w, KO), default_ids, current, SHARED, OWN)
        apply(w, steps)
        return steps

    def test_every_reader_gets_the_same_emails_after_the_migration(self):
        w = world()
        before = sends_before(w)
        self.migrate(w)
        self.assertEqual(sends_after(w), before)
        self.assertEqual(before[("ko", "daily")], {"ko1", "ko-no-choice", "both"})
        self.assertEqual(before[("ko", "weekly")], {"ko1", "ko-weekly", "ko-no-choice", "both"})

    def test_korean_only_readers_join_general_and_leave_the_english_send(self):
        w = world()
        steps = {s["id"]: s for s in self.migrate(w)}
        self.assertNotIn("ko-gone", steps, "unsubscribed readers are left alone")
        self.assertTrue(steps["ko1"]["join_default"])
        self.assertEqual(steps["ko1"]["mark"], "ko")
        self.assertFalse(steps["both"]["join_default"])
        self.assertIsNone(steps["both"]["mark"])
        self.assertEqual(w["ko-weekly"]["topics"]["t-daily-ko"], "opt_out")

    def test_rollback_restores_the_original_choices_and_segments(self):
        w = world()
        original = copy.deepcopy(w)
        self.migrate(w)
        marks = {cid: c.get("mark") for cid, c in w.items()}
        current = {cid: dict(c["topics"]) for cid, c in w.items()}
        apply(w, resend_topics.plan_rollback("ko", contacts(w, KO), marks, current, SHARED, OWN))
        self.assertEqual(sends_before(w), sends_before(original))
        for cid in original:
            self.assertEqual(w[cid]["segments"], original[cid]["segments"], cid)


if __name__ == "__main__":
    unittest.main()
