"""publish/email_editions.py delivers each edition by the shared fixture, and a
routed send never reaches a reader without an explicit opt-in."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "publish"))

import email_editions  # noqa: E402
import resend_topics  # noqa: E402

FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "email_editions.json").read_text(encoding="utf-8"))


class DeliveryTest(unittest.TestCase):
    def test_fixture_cases(self):
        for case in FIXTURE["delivery"]:
            with self.subTest(**{k: case[k] for k in ("env", "kind", "locale", "slot")}):
                got = email_editions.delivery(case["kind"], case["locale"], case["slot"], FIXTURE["envs"][case["env"]])
                want = case["expect"]
                self.assertEqual(None if got is None else got.__dict__, want)

    def test_routed_ids_cover_every_configured_edition_but_english(self):
        langs = {"ko": {"daily": "t-daily-ko", "weekly": "t-weekly-ko"},
                 "ru": {"daily": "t-daily-ru", "weekly": "t-weekly-ru"},
                 "zh-tw": {"daily": "t-daily-zh", "weekly": "t-weekly-zh"}}
        self.assertEqual(email_editions.all_routed_topic_ids(FIXTURE["envs"]["today"]), langs)
        self.assertEqual(
            email_editions.all_routed_topic_ids(FIXTURE["envs"]["with_us"]),
            {**langs, "en_us": {"daily": "t-daily-us", "weekly": "t-weekly-us"}},
        )
        self.assertEqual(email_editions.all_routed_topic_ids(FIXTURE["envs"]["english_only"]), {})


class FakeResend:
    """Contacts in one segment with the topic choices Resend reports for each."""

    def __init__(self, contacts):
        self._contacts = contacts
        self.patched = []

    def contacts(self, segment_id):
        return [{"id": c["id"], "email": c["email"], "unsubscribed": c.get("unsubscribed", False)} for c in self._contacts]

    def contact_topics(self, contact_id):
        return dict(next(c for c in self._contacts if c["id"] == contact_id)["topics"])

    def set_contact_topics(self, contact_id, choices):
        self.patched.append((contact_id, choices))
        next(c for c in self._contacts if c["id"] == contact_id)["topics"].update(choices)


class ReconcileTest(unittest.TestCase):
    def test_contacts_without_a_choice_are_opted_out_and_choices_are_kept(self):
        fake = FakeResend([
            {"id": "1", "email": "old-reader@x", "topics": {"t-daily": "opt_in"}},
            {"id": "2", "email": "ru-reader@x", "topics": {"t-daily": "opt_out", "t-daily-ru": "opt_in"}},
            {"id": "3", "email": "ru-weekly-only@x", "topics": {"t-daily-ru": "opt_out"}},
            {"id": "4", "email": "gone@x", "topics": {}, "unsubscribed": True},
        ])
        stats = resend_topics.reconcile_opt_outs(fake, "seg-general", ["t-daily-ru"])
        self.assertEqual(fake.patched, [("1", {"t-daily-ru": "opt_out"})])
        self.assertEqual(stats["opted_in"]["t-daily-ru"], ["ru-reader@x"])
        self.assertEqual(stats["contacts"], 3)

    def test_force_stores_opt_outs_but_never_touches_an_opt_in(self):
        fake = FakeResend([
            {"id": "1", "email": "old@x", "topics": {"t-ru": "opt_out"}},
            {"id": "2", "email": "ru@x", "topics": {"t-ru": "opt_in"}},
            {"id": "3", "email": "new@x", "topics": {}},
        ])
        stats = resend_topics.reconcile_opt_outs(fake, "seg", ["t-ru"], force=True)
        self.assertEqual(fake.patched, [("1", {"t-ru": "opt_out"}), ("3", {"t-ru": "opt_out"})])
        self.assertEqual(stats["opted_in"]["t-ru"], ["ru@x"])

    def test_dry_run_writes_nothing(self):
        fake = FakeResend([{"id": "1", "email": "a@x", "topics": {}}])
        stats = resend_topics.reconcile_opt_outs(fake, "seg", ["t"], dry_run=True)
        self.assertEqual(fake.patched, [])
        self.assertEqual(stats["set_opt_out"], 1)


class SendBroadcastTest(unittest.TestCase):
    """The broadcast payload for today's editions is exactly what it was; a
    routed edition reconciles first and skips when no one opted in."""

    def send(self, env, locale, kind="daily", recipients=("ru@x",)):
        import publish.publish_email as email

        posts = []

        class Resp:
            status_code = 200

            def raise_for_status(self):
                return None

        stats = {"contacts": 5, "set_opt_out": 0, "opted_in": {}}
        with mock.patch.dict("os.environ", dict(env, EMAIL_FROM="LLM Digest <d@x>"), clear=True), \
             mock.patch.object(email.requests, "post", side_effect=lambda url, **kw: posts.append(kw["json"]) or Resp()), \
             mock.patch.object(email.resend_topics, "reconcile_opt_outs",
                               side_effect=lambda client, seg, topics: {**stats, "opted_in": {t: list(recipients) for t in topics}}) as rec:
            sent = email.send_broadcast({"provider": "resend"}, "key", "S", "<p>b</p>", name="N", kind=kind, locale=locale)
        return sent, posts, rec

    def test_english_payload_uses_the_shared_topic_without_reconciling(self):
        env = FIXTURE["envs"]["today"]
        for kind in ("daily", "weekly"):
            with self.subTest(kind=kind):
                sent, posts, rec = self.send(env, "en", kind)
                self.assertTrue(sent)
                self.assertEqual(posts, [{
                    "segment_id": "seg-general", "from": "LLM Digest <d@x>", "subject": "S", "html": "<p>b</p>",
                    "text": posts[0]["text"], "send": True, "name": "N", "topic_id": f"t-{kind}",
                }])
                rec.assert_not_called()

    def test_routed_edition_reconciles_then_sends_with_its_topic(self):
        sent, posts, rec = self.send(FIXTURE["envs"]["today"], "ru")
        self.assertTrue(sent)
        rec.assert_called_once()
        self.assertEqual(rec.call_args.args[1:], ("seg-general", ["t-daily-ru"]))
        self.assertEqual((posts[0]["segment_id"], posts[0]["topic_id"]), ("seg-general", "t-daily-ru"))

    def test_routed_edition_with_no_subscribers_sends_nothing(self):
        sent, posts, _ = self.send(FIXTURE["envs"]["today"], "ru", recipients=())
        self.assertFalse(sent)
        self.assertEqual(posts, [])


if __name__ == "__main__":
    unittest.main()


class ResendBodyTest(unittest.TestCase):
    def test_topic_update_sends_a_bare_array(self):
        sent = []

        class Session:
            def request(self, method, url, **kw):
                sent.append((method, url, kw.get("json")))
                return type("R", (), {"status_code": 200, "ok": True, "text": ""})()

        client = resend_topics.Resend("k", session=Session(), sleep=lambda s: None)
        client.set_contact_topics("c1", {"t1": "opt_out"})
        self.assertEqual(sent, [("PATCH", "https://api.resend.com/contacts/c1/topics", [{"id": "t1", "subscription": "opt_out"}])])
