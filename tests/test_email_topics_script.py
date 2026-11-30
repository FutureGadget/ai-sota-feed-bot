"""scripts/email_topics.py test-send sends only when the edition's opted-in
readers are exactly the test addresses, and logs no full address."""

from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "publish"))

import email_topics  # noqa: E402

ENV = {
    "EMAIL_API_KEY": "k", "EMAIL_SEGMENT_ID": "seg-general", "EMAIL_FROM": "d@x", "EMAIL_TEST_TO": "owner+old@mail.test",
    "EMAIL_TOPIC_ID_DAILY_RU": "t-daily-ru", "EMAIL_TOPIC_ID_WEEKLY_RU": "t-weekly-ru",
}
TEST = "owner+llmdigest-ru-test@mail.test"


class Ok:
    status_code = 200
    ok = True

    def raise_for_status(self):
        return None

    def json(self):
        return {"id": "b1"}


def run(opted_in, apply=True):
    calls = []

    class Client:
        def __init__(self, key):
            pass

        def call(self, method, path, **kw):
            calls.append((method, path))
            return Ok()

    stats = {"contacts": 3, "set_opt_out": 0, "opted_in": {"t-daily-ru": opted_in, "t-weekly-ru": opted_in}}
    out = io.StringIO()
    argv = ["email_topics.py", "test-send", "--edition", "ru"] + (["--apply"] if apply else [])
    with mock.patch.dict(os.environ, ENV, clear=True), \
         mock.patch.object(email_topics.resend_topics, "Resend", Client), \
         mock.patch.object(email_topics.resend_topics, "reconcile_opt_outs", return_value=stats), \
         mock.patch.object(email_topics.requests, "post", return_value=Ok()) as signup, \
         mock.patch.object(sys, "argv", argv), redirect_stdout(out):
        try:
            email_topics.main()
            code = 0
        except SystemExit as e:
            code = e.code
    return code, calls, signup, out.getvalue()


class TestSendGuard(unittest.TestCase):
    def test_sends_when_only_the_test_address_is_opted_in(self):
        code, calls, signup, out = run([TEST])
        self.assertEqual(code, 0)
        self.assertEqual(signup.call_args.kwargs["json"], {"email": TEST, "locale": "ru"})
        self.assertIn(("POST", "/broadcasts"), calls)
        self.assertNotIn(TEST, out)

    def test_aborts_when_a_real_reader_would_receive_it(self):
        code, calls, _, out = run([TEST, "reader@example.com"])
        self.assertIn("ABORT", str(code))
        self.assertNotIn(("POST", "/broadcasts"), calls)
        self.assertNotIn("reader@example.com", out)

    def test_report_only_without_apply(self):
        code, calls, _, out = run([TEST], apply=False)
        self.assertEqual(code, 0)
        self.assertNotIn(("POST", "/broadcasts"), calls)
        self.assertIn("guard passed", out)


if __name__ == "__main__":
    unittest.main()
