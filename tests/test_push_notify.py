"""pipeline/push_notify.py: what changed, who hears about it, and when.

Detection and delivery are pure (``step``); these tests feed it fixture inputs
and check the pushes and the state it returns. The last class sends through the
real pywebpush to a local push service and decrypts what arrives.
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import yaml

from pipeline import locales
from pipeline import push_notify as push

ROOT = Path(__file__).resolve().parents[1]
CFG = push.Config()
UI = {code: locales.ui(code) for code in locales.LOCALES}
PAGES = {
    "/story/aaaa", "/ko/story/aaaa", "/story/bbbb", "/story/cccc", "/story/dddd",
    "/storyline/qwen-4", "/daily/2026-12-04", "/ko/daily/2026-12-04", "/weekly/2026-W49",
}


def site(texts=None) -> push.Site:
    return push.Site(exists=PAGES.__contains__, texts=texts or {}, ui=UI)


def story(sid: str, title: str) -> dict:
    return {"sid": sid, "url": f"https://example.com/{sid}", "title": title}


def inputs(**overrides) -> push.Inputs:
    base = dict(front=[], watches=[], latest_watch="", storylines=[], latest_storyline="", daily=None, weekly=None)
    base.update(overrides)
    return push.Inputs(**base)


def sub(locale="en", time_zone="UTC", watching=(), following=(), **prefs) -> dict:
    return {
        "endpoint": "https://fcm.googleapis.com/fcm/send/x",
        "keys": {"p256dh": "p", "auth": "a"},
        "locale": locale,
        "time_zone": time_zone,
        "prefs": prefs,
        "watch": list(watching),
        "follows": list(following),
    }


# A state past its first run: every cursor exists.
STARTED = {
    "front_seen": {},
    "watch_through": "2026-12-04T00:00:00+00:00",
    "storylines_through": "2026-12-04T00:00:00+00:00",
    "daily": "2026-12-03",
    "weekly": "2026-W48",
}
NOON = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


def run(state, subs, inp, now=NOON, texts=None):
    next_state, deliveries, events = push.step(state, subs, inp, site(texts), now, CFG)
    return next_state, {d.key: d.payload for d in deliveries}, events


class DetectTest(unittest.TestCase):
    def test_the_first_run_records_cursors_and_pushes_nothing(self) -> None:
        inp = inputs(
            front=[story("aaaa", "A")],
            latest_watch="2026-12-04T01:00:00+00:00",
            latest_storyline="2026-12-04T02:00:00+00:00",
            daily={"date": "2026-12-04", "text": "D"},
            weekly={"week": "2026-W49", "text": "W"},
        )
        state, pushes, events = run({}, {"s": sub()}, inp)
        self.assertEqual(events, [])
        self.assertEqual(pushes, {})
        self.assertEqual(list(state["front_seen"]), ["aaaa"])
        self.assertEqual(state["watch_through"], "2026-12-04T01:00:00+00:00")
        self.assertEqual(state["storylines_through"], "2026-12-04T02:00:00+00:00")
        self.assertEqual((state["daily"], state["weekly"]), ("2026-12-04", "2026-W49"))

    def test_the_front_page_is_the_first_seated_stories_of_the_brief(self) -> None:
        feed = [
            {"url": "https://example.com/a", "title": "A", "reader_seat": "changed"},
            {"url": "https://example.com/b", "title": "B", "reader_seat": "proven"},
            {"url": "https://example.com/c", "title": "C", "reader_seat": "fill"},
            {"url": "https://example.com/d", "title": "D", "reader_seat": "ranked"},
        ]
        self.assertEqual([s["title"] for s in push.front_page(feed, 2)], ["A", "B"])
        self.assertEqual([s["title"] for s in push.front_page(feed, 5)], ["A", "B", "C"])

    def test_the_seats_are_the_ones_the_brief_order_gives(self) -> None:
        source = (ROOT / "lib" / "reader-order.js").read_text(encoding="utf-8")
        seats = re.search(r"const SEATED = new Set\(\[([^\]]+)\]\)", source)
        self.assertEqual(set(re.findall(r"'(\w+)'", seats.group(1))), set(push.FRONT_SEATS))

    def test_an_unlabelled_brief_has_no_front_page(self) -> None:
        # Newest first: every arrival would lead it and push.
        feed = [{"url": f"https://example.com/{n}", "title": str(n), "reader_seat": "unlabelled"} for n in range(6)]
        self.assertEqual(push.front_page(feed, 5), [])

    def test_only_stories_new_to_the_front_page_are_events(self) -> None:
        state = {**STARTED, "front_seen": {"aaaa": "2026-12-04T10:00:00+00:00"}}
        inp = inputs(front=[story("aaaa", "Old"), story("bbbb", "New")])
        _, _, events = run(state, {}, inp)
        self.assertEqual([e.id for e in events], ["story:bbbb"])

    def test_a_story_that_leaves_and_returns_does_not_push_again(self) -> None:
        first, _, _ = run(STARTED, {}, inputs(front=[story("aaaa", "A")]))
        gone, _, _ = run(first, {}, inputs(front=[story("bbbb", "B")]), NOON + timedelta(hours=2))
        _, _, events = run(gone, {}, inputs(front=[story("aaaa", "A"), story("bbbb", "B")]), NOON + timedelta(hours=4))
        self.assertEqual(events, [])

    def test_a_recap_is_an_event_when_its_date_changes(self) -> None:
        inp = inputs(daily={"date": "2026-12-04", "text": "D"}, weekly={"week": "2026-W48", "text": "W"})
        _, _, events = run(STARTED, {}, inp)
        self.assertEqual([e.id for e in events], ["daily:2026-12-04"])


class TargetingTest(unittest.TestCase):
    WATCH = inputs(watches=[{"slug": "claude-code", "label": "Claude Code", "items": [
        {"sid": "cccc", "title": "Claude Code 3", "url": "https://example.com/cccc", "first_seen": "2026-12-04T05:00:00+00:00"},
    ]}], latest_watch="2026-12-04T05:00:00+00:00")

    def test_a_watch_event_reaches_only_readers_who_watch_that_topic(self) -> None:
        subs = {"watcher": sub(watching=["claude-code"]), "other": sub(watching=["gemini"]), "off": sub(watching=["claude-code"], watch=False)}
        _, pushes, _ = run(STARTED, subs, self.WATCH)
        self.assertEqual(list(pushes), ["watcher"])
        self.assertEqual(pushes["watcher"], {
            "title": "Watchlist · Claude Code",
            "body": "Claude Code 3",
            "url": "/story/cccc?from=push",
        })

    def test_a_storyline_event_reaches_only_its_followers(self) -> None:
        inp = inputs(storylines=[{"slug": "qwen-4", "label": "Qwen 4", "latest_title": "Qwen 4 ships",
                                  "last_updated": "2026-12-04T06:00:00+00:00", "latest_url": ""}],
                     latest_storyline="2026-12-04T06:00:00+00:00")
        _, pushes, _ = run(STARTED, {"follower": sub(following=["qwen-4"]), "other": sub()}, inp)
        self.assertEqual(list(pushes), ["follower"])
        self.assertEqual(pushes["follower"]["title"], "Storyline update · Qwen 4")
        self.assertEqual(pushes["follower"]["url"], "/storyline/qwen-4?from=push")

    def test_a_switched_off_trigger_sends_nothing(self) -> None:
        reader = sub()
        reader["prefs"] = {"front": False}
        _, pushes, _ = run(STARTED, {"s": reader}, inputs(front=[story("aaaa", "A")]))
        self.assertEqual(pushes, {})


class FoldTest(unittest.TestCase):
    def test_several_events_fold_into_one_push_led_by_the_front_page(self) -> None:
        inp = inputs(
            front=[story("aaaa", "Front A"), story("bbbb", "Front B")],
            watches=TargetingTest.WATCH.watches,
            latest_watch=TargetingTest.WATCH.latest_watch,
            daily={"date": "2026-12-04", "text": "Recap lead"},
        )
        _, pushes, _ = run(STARTED, {"s": sub(watching=["claude-code"])}, inp)
        self.assertEqual(pushes["s"], {
            "title": "New on the front page",
            "body": "Front A\nAnd 3 more",
            "url": "/story/aaaa?from=push",
        })

    def test_a_followed_storyline_leads_a_watched_topic(self) -> None:
        inp = inputs(
            watches=TargetingTest.WATCH.watches,
            latest_watch=TargetingTest.WATCH.latest_watch,
            storylines=[{"slug": "qwen-4", "label": "Qwen 4", "latest_title": "Qwen 4 ships",
                         "last_updated": "2026-12-04T06:00:00+00:00", "latest_url": ""}],
            latest_storyline="2026-12-04T06:00:00+00:00",
        )
        _, pushes, _ = run(STARTED, {"s": sub(watching=["claude-code"], following=["qwen-4"])}, inp)
        self.assertEqual(pushes["s"]["title"], "Storyline update · Qwen 4")
        self.assertEqual(pushes["s"]["body"], "Qwen 4 ships\nAnd 1 more")

    def test_a_story_both_watched_and_on_the_front_page_counts_once_as_front_page(self) -> None:
        watched = TargetingTest.WATCH.watches
        inp = inputs(front=[story("cccc", "Claude Code 3")], watches=watched, latest_watch=TargetingTest.WATCH.latest_watch)
        _, pushes, _ = run(STARTED, {"s": sub(watching=["claude-code"])}, inp)
        self.assertEqual(pushes["s"]["title"], "New on the front page")
        self.assertEqual(pushes["s"]["body"], "Claude Code 3")

    def test_the_push_is_in_the_readers_language_and_opens_their_page(self) -> None:
        texts = {"ko": {"https://example.com/aaaa": "한국어 제목", "daily:2026-12-04": "리캡 첫 줄"}}
        inp = inputs(front=[story("aaaa", "English title"), story("bbbb", "Second")])
        _, pushes, _ = run(STARTED, {"ko": sub("ko"), "ru": sub("ru")}, inp, texts=texts)
        self.assertEqual(pushes["ko"], {"title": "1면에 새로 올라온 기사", "body": "한국어 제목\n외 1건", "url": "/ko/story/aaaa?from=push"})
        # No Russian page or translation yet: Russian heading, English story and page.
        self.assertEqual(pushes["ru"], {"title": "Новое на первой полосе", "body": "English title\nИ ещё 1", "url": "/story/aaaa?from=push"})

    def test_a_page_that_does_not_exist_opens_the_home_page(self) -> None:
        _, pushes, _ = run(STARTED, {"ko": sub("ko")}, inputs(front=[story("eeee", "No page")]))
        self.assertEqual(pushes["ko"]["url"], "/ko/?from=push")

    def test_a_recap_push_names_the_recap_and_opens_it(self) -> None:
        texts = {"ko": {"daily:2026-12-04": "리캡 첫 줄"}}
        inp = inputs(daily={"date": "2026-12-04", "text": "Recap lead"})
        _, pushes, _ = run(STARTED, {"en": sub(), "ko": sub("ko")}, inp, texts=texts)
        self.assertEqual(pushes["en"], {"title": "The daily recap is ready", "body": "Recap lead", "url": "/daily/2026-12-04?from=push"})
        self.assertEqual(pushes["ko"]["url"], "/ko/daily/2026-12-04?from=push")
        self.assertEqual(pushes["ko"]["body"], "리캡 첫 줄")


class GuardrailTest(unittest.TestCase):
    FRONT = inputs(front=[story("aaaa", "A")])

    def test_quiet_hours_follow_each_readers_time_zone(self) -> None:
        at = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)
        subs = {"seoul": sub(time_zone="Asia/Seoul"), "london": sub(time_zone="Europe/London"),
                "la": sub(time_zone="America/Los_Angeles")}
        state, pushes, _ = run(STARTED, subs, self.FRONT, at)
        self.assertEqual(list(pushes), ["london"])  # Seoul 23:00 and Los Angeles 06:00 are quiet
        self.assertEqual(len(state["subs"]["seoul"]["held"]), 1)
        self.assertEqual(len(state["subs"]["la"]["held"]), 1)

    def test_held_events_fold_into_one_morning_push(self) -> None:
        night = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)  # 23:00 in Seoul
        state, pushes, _ = run(STARTED, {"s": sub(time_zone="Asia/Seoul")}, self.FRONT, night)
        self.assertEqual(pushes, {})
        later = inputs(front=[story("aaaa", "A"), story("bbbb", "B")])
        state, pushes, _ = run(state, {"s": sub(time_zone="Asia/Seoul")}, later, night + timedelta(hours=3))
        self.assertEqual(pushes, {})
        morning = night + timedelta(hours=8, minutes=30)  # 07:30 in Seoul, nothing new
        state, pushes, _ = run(state, {"s": sub(time_zone="Asia/Seoul")}, later, morning)
        self.assertEqual(pushes["s"]["body"], "A\nAnd 1 more")
        self.assertEqual(state["subs"]["s"]["held"], [])

    def test_the_daily_cap_holds_events_until_the_next_local_day(self) -> None:
        capped = {**STARTED, "subs": {"s": {"day": "2026-12-04", "sent": CFG.daily_cap, "held": []}}}
        state, pushes, _ = run(capped, {"s": sub()}, self.FRONT)
        self.assertEqual(pushes, {})
        self.assertEqual(state["subs"]["s"]["sent"], CFG.daily_cap)
        next_day = datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc)
        state, pushes, _ = run(state, {"s": sub()}, self.FRONT, next_day)
        self.assertEqual(pushes["s"]["body"], "A")
        self.assertEqual(state["subs"]["s"], {**state["subs"]["s"], "day": "2026-12-05", "sent": 1, "held": []})

    def test_each_push_counts_toward_the_cap(self) -> None:
        state = STARTED
        sent = 0
        for hour in range(CFG.daily_cap + 2):
            inp = inputs(front=[story(f"s{hour:03d}", f"Story {hour}")])
            state, pushes, _ = run(state, {"s": sub()}, inp, datetime(2026, 12, 4, 8 + hour, 0, tzinfo=timezone.utc))
            sent += len(pushes)
        self.assertEqual(sent, CFG.daily_cap)

    def test_a_held_event_older_than_the_limit_is_dropped(self) -> None:
        old = {"id": "story:zzzz", "kind": "front", "rank": 0, "heading": "h", "text": "Stale", "url": "/",
               "at": (NOON - timedelta(hours=CFG.held_max_hours + 1)).isoformat()}
        state = {**STARTED, "subs": {"s": {"day": "2026-12-04", "sent": 0, "held": [old]}}}
        _, pushes, _ = run(state, {"s": sub()}, self.FRONT)
        self.assertEqual(pushes["s"]["body"], "A")

    def test_paused_readers_get_nothing_and_keep_nothing(self) -> None:
        reader = sub()
        reader["prefs"] = {"paused": True}
        state, pushes, _ = run(STARTED, {"s": reader}, self.FRONT)
        self.assertEqual(pushes, {})
        self.assertEqual(state["subs"]["s"]["held"], [])

    def test_a_held_event_follows_the_switches_at_send_time(self) -> None:
        night = datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc)  # 23:00 in Seoul
        inp = inputs(storylines=[{"slug": "qwen-4", "label": "Qwen 4", "latest_title": "Qwen 4 ships",
                                  "last_updated": "2026-12-04T13:00:00+00:00", "latest_url": ""}],
                     latest_storyline="2026-12-04T13:00:00+00:00")
        state, _, _ = run(STARTED, {"s": sub(time_zone="Asia/Seoul", following=["qwen-4"])}, inp, night)
        self.assertEqual(len(state["subs"]["s"]["held"]), 1)
        morning = night + timedelta(hours=9)
        _, pushes, _ = run(state, {"s": sub(time_zone="Asia/Seoul")}, inputs(latest_storyline=inp.latest_storyline), morning)
        self.assertEqual(pushes, {})  # unfollowed overnight

    def test_a_reader_never_hears_the_same_story_twice(self) -> None:
        watched = TargetingTest.WATCH
        state, pushes, _ = run(STARTED, {"s": sub(watching=["claude-code"])}, watched)
        self.assertEqual(len(pushes), 1)
        later = inputs(front=[story("cccc", "Claude Code 3")], latest_watch=watched.latest_watch)
        _, pushes, _ = run(state, {"s": sub(watching=["claude-code"])}, later, NOON + timedelta(hours=2))
        self.assertEqual(pushes, {})

    def test_the_copy_names_the_configured_quiet_hours(self) -> None:
        self.assertEqual((CFG.quiet_start_hour, CFG.quiet_end_hour), (push.load_config().quiet_start_hour, push.load_config().quiet_end_hour))
        for key in ("push.hint", "push.cardBody"):
            self.assertIn(f"{CFG.quiet_start_hour - 12}\u00a0pm", UI["en"][key])
            self.assertIn(f"{CFG.quiet_end_hour}\u00a0am", UI["en"][key])


class TriggerTest(unittest.TestCase):
    """The sender runs after every deploy, whoever started the deploy."""

    WORKFLOWS = ROOT / ".github" / "workflows"

    def workflow(self, name: str) -> dict:
        return yaml.safe_load((self.WORKFLOWS / name).read_text(encoding="utf-8"))

    def test_no_workflow_waits_for_a_workflow_run_event(self) -> None:
        # The hourly feed starts its deploy with GITHUB_TOKEN, and a run started
        # that way emits no workflow_run event: from 2026-12-04 to 2026-12-12 the
        # sender followed 110 of 110 deploys a push started and 1 of 160 others.
        for path in sorted(self.WORKFLOWS.glob("*.yml")):
            triggers = yaml.safe_load(path.read_text(encoding="utf-8"))[True]  # YAML 1.1 reads the key "on" as true
            names = [triggers] if isinstance(triggers, str) else list(triggers)
            self.assertNotIn("workflow_run", names, path.name)

    def test_every_deploy_starts_the_sender_on_the_commit_it_deployed(self) -> None:
        deploy = self.workflow("deploy-cloudflare.yml")
        start = deploy["jobs"]["deploy"]["steps"][-1]
        self.assertIn("gh workflow run push-notify.yml", start["run"])
        self.assertIn("dry_run=false", start["run"])
        self.assertIn('ref="$GITHUB_SHA"', start["run"])
        self.assertEqual(deploy["permissions"]["actions"], "write")
        # recap_guard reads the deploy run's conclusion; a sender that could not
        # start must not turn a finished deploy red.
        self.assertIs(start["continue-on-error"], True)

        sender = self.workflow("push-notify.yml")
        self.assertIs(sender[True]["workflow_dispatch"]["inputs"]["dry_run"]["default"], True)
        checkout = sender["jobs"]["notify"]["steps"][0]
        self.assertEqual(checkout["with"]["ref"], "${{ inputs.ref || github.sha }}")


class DeliverTest(unittest.TestCase):
    def test_gone_subscriptions_are_deleted_and_others_kept(self) -> None:
        deliveries = [push.Delivery(key, sub(), {"title": "t", "body": "b", "url": "/"}) for key in ("ok", "gone", "missing", "down")]
        statuses = {"ok": 201, "gone": 410, "missing": 404, "down": 503}
        deleted = []
        sent = iter(statuses.values())
        counts = push.deliver(deliveries, lambda s, p: next(sent), deleted.append)
        self.assertEqual(counts, {"sent": 1, "failed": 3, "pruned": 2})
        self.assertEqual(deleted, ["gone", "missing"])

    def test_without_secrets_the_job_is_a_clean_no_op(self) -> None:
        out = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(out):
            self.assertEqual(push.main([]), 0)
        self.assertIn("push_skipped reason=missing_env names=VAPID_PRIVATE_KEY,CLOUDFLARE_ACCOUNT_ID", out.getvalue())

    def test_only_a_missing_state_reads_as_empty(self) -> None:
        store = push.R2Store("acct", "bucket", "id", "secret")

        def aws(stderr: str, code: int):
            return mock.Mock(returncode=code, stderr=stderr, stdout="")

        with mock.patch.object(push.subprocess, "run", return_value=aws("An error occurred (404) when calling the HeadObject operation: Not Found", 254)):
            self.assertEqual(store.read_state(), {})
        with mock.patch.object(push.subprocess, "run", return_value=aws("Could not connect to the endpoint URL", 255)):
            with self.assertRaises(RuntimeError):
                store.read_state()

    def test_a_stored_record_that_is_not_a_subscription_is_skipped(self) -> None:
        self.assertIsNone(push.parse_subscription({"endpoint": "http://x", "keys": {"p256dh": "p", "auth": "a"}}))
        self.assertIsNone(push.parse_subscription(["not", "a", "record"]))
        parsed = push.parse_subscription({"endpoint": "https://x", "keys": {"p256dh": "p", "auth": "a"}, "locale": "xx"})
        self.assertEqual(parsed["locale"], locales.DEFAULT)


try:
    import http_ece
    import pywebpush  # noqa: F401
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
except ImportError:  # requirements.txt installs these in CI
    http_ece = None


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


@unittest.skipIf(http_ece is None, "pywebpush is not installed")
class WebPushWireTest(unittest.TestCase):
    """The real sender against a local push service."""

    def setUp(self) -> None:
        received = self.received = []
        status = self.status = [201]

        class Service(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((self.headers, body))
                self.send_response(status[0])
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Service)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        public = self.client.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.sub = {"endpoint": f"http://127.0.0.1:{self.server.server_port}/push/abc",
                    "keys": {"p256dh": b64url(public), "auth": b64url(self.auth)}}
        vapid = ec.generate_private_key(ec.SECP256R1())
        self.vapid_key = b64url(vapid.private_numbers().private_value.to_bytes(32, "big"))

    def tearDown(self) -> None:
        self.server.shutdown()

    def test_the_payload_arrives_encrypted_signed_and_readable_by_the_browser(self) -> None:
        payload = {"title": "1면에 새로 올라온 기사", "body": "제목\n외 1건", "url": "/ko/story/aaaa?from=push"}
        status = push.webpush_sender(self.vapid_key, CFG)(self.sub, payload)
        self.assertEqual(status, 201)
        headers, body = self.received[0]
        self.assertTrue(headers.get("Authorization", "").startswith("vapid t="))
        self.assertEqual(headers.get("TTL"), str(CFG.ttl_seconds))
        plain = http_ece.decrypt(body, private_key=self.client, auth_secret=self.auth, version="aes128gcm")
        self.assertEqual(json.loads(plain), payload)

    def test_a_gone_endpoint_reports_its_status(self) -> None:
        self.status[0] = 410
        self.assertEqual(push.webpush_sender(self.vapid_key, CFG)(self.sub, {"title": "t"}), 410)

    def test_keys_off_the_curve_are_pruned_and_the_run_goes_on(self) -> None:
        bad = {**self.sub, "keys": {"p256dh": b64url(b"\x04" + b"\x01" * 64), "auth": b64url(self.auth)}}
        send = push.webpush_sender(self.vapid_key, CFG)
        deliveries = [push.Delivery("bad", bad, {"title": "t"}), push.Delivery("good", self.sub, {"title": "t"})]
        deleted = []
        counts = push.deliver(deliveries, send, deleted.append)
        self.assertEqual(counts, {"sent": 1, "failed": 1, "pruned": 1})
        self.assertEqual(deleted, ["bad"])
        self.assertEqual(len(self.received), 1)


if __name__ == "__main__":
    unittest.main()
