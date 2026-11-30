"""Set up and verify topic-routed email editions (Russian, US morning) in Resend.

Run from .github/workflows/email-topics.yml. Every action is safe to repeat.
The repository is public, so its logs are public: this prints counts and masked
addresses only.

  audit      read only: each topic's opt-in / opt-out / no-choice counts in the
             default segment
  setup      create the missing edition topics (default opt_out, private) and
             the `edition` contact property; prints the secrets to set
  reconcile  store an explicit opt_out on every reader in the default segment
             who is not opted in to a routed topic (--apply to write)
  test-send  sign up plus-addressed copies of EMAIL_TEST_TO through the live
             site for one edition, reconcile, then send a [TEST] broadcast with
             that edition's daily topic, but only if its opted-in readers are
             exactly the test addresses
  cleanup    delete the test contacts
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "publish"))
import email_editions  # noqa: E402
import resend_topics  # noqa: E402

SITE = "https://www.llm-digest.com"
# The topics each routed edition needs. Names show on the preference page of the
# readers opted in to them (private topics are hidden from everyone else).
EDITION_TOPICS = {
    "ru": {
        "env": {"daily": "EMAIL_TOPIC_ID_DAILY_RU", "weekly": "EMAIL_TOPIC_ID_WEEKLY_RU"},
        "name": {"daily": "Ежедневная сводка (RU)", "weekly": "Обзор недели (RU)"},
        "signup": {"locale": "ru"},
    },
    "zh-tw": {
        "env": {"daily": "EMAIL_TOPIC_ID_DAILY_ZH_TW", "weekly": "EMAIL_TOPIC_ID_WEEKLY_ZH_TW"},
        "name": {"daily": "每日簡報 (繁體中文)", "weekly": "每週回顧 (繁體中文)"},
        "signup": {"locale": "zh-tw"},
    },
    "en_us": {
        "env": {"daily": "EMAIL_TOPIC_ID_DAILY_EN_US", "weekly": "EMAIL_TOPIC_ID_WEEKLY_EN_US"},
        "name": {"daily": "Daily brief (US morning)", "weekly": "Weekly recap (US morning)"},
        "signup": {"locale": "en", "send_time": "us"},
    },
}


def mask(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"


def test_addresses(edition: str) -> list[str]:
    base = os.environ.get("EMAIL_TEST_TO", "").strip()
    local, _, domain = base.partition("@")
    if not domain:
        sys.exit("EMAIL_TEST_TO is not set")
    local = local.split("+", 1)[0]
    return [f"{local}+llmdigest-{edition.replace('_', '-')}-test@{domain}"]


def topic_counts(client: resend_topics.Resend, segment: str, topic_ids: dict[str, str]) -> dict:
    counts = {label: {"opt_in": 0, "opt_out": 0, "none": 0} for label in topic_ids}
    total = 0
    for contact in client.contacts(segment):
        if contact.get("unsubscribed"):
            continue
        total += 1
        current = client.contact_topics(contact["id"])
        for label, tid in topic_ids.items():
            counts[label][current.get(tid) or "none"] += 1
    return {"contacts": total, "topics": counts}


def known_topic_ids() -> dict[str, str]:
    ids = {
        "daily (shared)": os.environ.get("EMAIL_TOPIC_ID_DAILY", "").strip(),
        "weekly (shared)": os.environ.get("EMAIL_TOPIC_ID_WEEKLY", "").strip(),
    }
    for edition, spec in EDITION_TOPICS.items():
        for kind, name in spec["env"].items():
            ids[f"{kind} ({edition})"] = os.environ.get(name, "").strip()
    return {k: v for k, v in ids.items() if v}


def cmd_audit(client, segment, args):
    result = topic_counts(client, segment, known_topic_ids())
    print(f"default segment: {result['contacts']} subscribed contacts")
    for label, c in result["topics"].items():
        print(f"  {label:22} opt_in={c['opt_in']:4} opt_out={c['opt_out']:4} no_choice={c['none']:4}")


def cmd_setup(client, segment, args):
    existing = {t["name"]: t["id"] for t in client.topics()}
    for edition, spec in EDITION_TOPICS.items():
        for kind, name in spec["name"].items():
            if name in existing:
                tid = existing[name]
                print(f"exists  {spec['env'][kind]}={tid}")
                continue
            r = client.call("POST", "/topics", json={
                "name": name, "default_subscription": "opt_out", "visibility": "private",
                "description": f"LLM Digest {kind} email, {edition} edition",
            })
            r.raise_for_status()
            print(f"created {spec['env'][kind]}={r.json()['id']}")
    r = client.call("GET", "/contact-properties")
    keys = {p.get("key") for p in (r.json().get("data") or [])} if r.ok else set()
    if "edition" in keys:
        print("contact property `edition` exists")
    else:
        r = client.call("POST", "/contact-properties", json={"key": "edition", "type": "string", "fallback_value": ""})
        print(f"contact property `edition`: {'created' if r.ok else f'failed {r.status_code}'}")
    print("Set each id above as a GitHub secret and a Cloudflare worker secret, under the name shown.")


def routed_ids() -> list[str]:
    ids = []
    for spec in EDITION_TOPICS.values():
        ids += [os.environ.get(n, "").strip() for n in spec["env"].values()]
    return [i for i in ids if i]


def cmd_reconcile(client, segment, args):
    ids = routed_ids()
    if not ids:
        sys.exit("no routed topic ids are set")
    # An admin reconcile stores the opt-out on every reader not opted in, even
    # where Resend already reports one, so no send depends on a topic default.
    stats = resend_topics.reconcile_opt_outs(client, segment, ids, dry_run=not args.apply, force=True)
    verb = "set" if args.apply else "would set"
    print(f"contacts={stats['contacts']} {verb}_opt_out={stats['set_opt_out']}")
    for tid, emails in stats["opted_in"].items():
        print(f"  topic {tid[:8]}… opted_in={len(emails)} {[mask(e) for e in emails]}")


def cmd_test_send(client, segment, args):
    spec = EDITION_TOPICS[args.edition]
    daily = os.environ.get(spec["env"]["daily"], "").strip()
    if not daily or not routed_ids():
        sys.exit(f"{spec['env']['daily']} is not set")
    tests = test_addresses(args.edition)
    for email in tests:
        r = requests.post(f"{SITE}/api/subscribe", json={"email": email, **spec["signup"]}, timeout=30)
        print(f"signup {mask(email)} via site: {r.status_code}")
        r.raise_for_status()
    stats = resend_topics.reconcile_opt_outs(client, segment, routed_ids())
    recipients = sorted(stats["opted_in"][daily])
    print(f"contacts={stats['contacts']} set_opt_out={stats['set_opt_out']} recipients={[mask(e) for e in recipients]}")
    if recipients != sorted(tests):
        sys.exit("ABORT: the topic's recipients are not exactly the test addresses; nothing was sent")
    if not args.apply:
        print("guard passed; run with apply to send the test broadcast")
        return
    r = client.call("POST", "/broadcasts", json={
        "segment_id": segment, "topic_id": daily, "from": os.environ["EMAIL_FROM"], "send": True,
        "name": f"[TEST] {args.edition} routing check",
        "subject": f"[TEST] LLM Digest {args.edition} routing check",
        "html": f"<p>Routing test for the {args.edition} edition. Only test addresses should get this.</p>"
                "<p><a href=\"{{{RESEND_UNSUBSCRIBE_URL}}}\">unsubscribe</a></p>",
    })
    r.raise_for_status()
    print(f"test broadcast sent: {r.json().get('id')}. Check its recipient count in Resend: it must be {len(tests)}.")


def cmd_cleanup(client, segment, args):
    for email in test_addresses(args.edition):
        r = client.call("DELETE", f"/contacts/{email}")
        print(f"delete {mask(email)}: {r.status_code}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["audit", "setup", "reconcile", "test-send", "cleanup"])
    ap.add_argument("--edition", choices=sorted(EDITION_TOPICS), default="ru")
    ap.add_argument("--apply", action="store_true", help="write (reconcile) or send (test-send)")
    args = ap.parse_args()
    key = os.environ.get("EMAIL_API_KEY", "").strip()
    segment = email_editions.own_segment("en")
    if not key or not segment:
        sys.exit("EMAIL_API_KEY and EMAIL_SEGMENT_ID are required")
    client = resend_topics.Resend(key)
    {"audit": cmd_audit, "setup": cmd_setup, "reconcile": cmd_reconcile,
     "test-send": cmd_test_send, "cleanup": cmd_cleanup}[args.action](client, segment, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
