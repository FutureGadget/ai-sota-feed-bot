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
  migrate-ko move Korean readers from the Korean segment into the default one on
             the Korean topics, keeping each reader's daily/weekly choice
             (--apply to write). Run before unsetting EMAIL_SEGMENT_ID_KO.
  rollback-ko undo migrate-ko (--apply to write); then set EMAIL_SEGMENT_ID_KO
             back. The Korean segment itself is never changed.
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
    "ko": {
        "env": {"daily": "EMAIL_TOPIC_ID_DAILY_KO", "weekly": "EMAIL_TOPIC_ID_WEEKLY_KO"},
        "name": {"daily": "데일리 브리프 (한국어)", "weekly": "위클리 리캡 (한국어)"},
        "signup": {"locale": "ko"},
    },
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


def _ko_ids():
    shared = {k: os.environ.get(n, "").strip() for k, n in email_editions.SHARED_TOPIC_ENV.items()}
    own = {k: os.environ.get(n, "").strip() for k, n in EDITION_TOPICS["ko"]["env"].items()}
    ko_segment = os.environ.get("EMAIL_SEGMENT_ID_KO", "").strip()
    if not all(shared.values()) or not all(own.values()) or not ko_segment:
        sys.exit("needs EMAIL_SEGMENT_ID_KO, the shared daily/weekly topics, and both Korean topics")
    return ko_segment, shared, own


def _recipients(client, segment, topic_ids):
    """kind -> how many subscribed contacts in ``segment`` are opted in."""
    counts = dict.fromkeys(topic_ids, 0)
    for c in client.contacts(segment):
        if c.get("unsubscribed"):
            continue
        cur = client.contact_topics(c["id"])
        for kind, tid in topic_ids.items():
            counts[kind] += cur.get(tid) == "opt_in"
    return counts


def cmd_migrate_ko(client, segment, args):
    ko_segment, shared, own = _ko_ids()
    ko_contacts = client.contacts(ko_segment)
    default_ids = {c["id"] for c in client.contacts(segment)}
    current = {c["id"]: client.contact_topics(c["id"]) for c in ko_contacts if not c.get("unsubscribed")}
    before = {k: sum(current[i].get(shared[k]) == "opt_in" for i in current) for k in ("daily", "weekly")}
    steps = resend_topics.plan_segment_to_topics("ko", ko_contacts, default_ids, current, shared, own)
    both = sum(1 for s in steps if not s["join_default"])
    print(f"korean segment: {len(ko_contacts)} contacts, {len(steps)} subscribed, {both} also in the default segment")
    print(f"korean sends today reach: daily={before['daily']} weekly={before['weekly']}")
    if not args.apply:
        print("dry run; run with apply to migrate")
        return
    for s in steps:
        # Own topics first, then the segment, then the shared opt-outs: a step
        # cut short never leaves a reader receiving nothing it chose.
        client.set_contact_topics(s["id"], {own[k]: s["topics"][own[k]] for k in ("daily", "weekly")})
        if s["join_default"]:
            client.add_to_segment(s["id"], segment)
            client.set_contact_topics(s["id"], {shared[k]: "opt_out" for k in ("daily", "weekly")})
        if s["mark"]:
            client.set_properties(s["id"], {"edition": s["mark"]})
    after = _recipients(client, segment, own)
    print(f"migrated {len(steps)}; korean topics in the default segment reach: daily={after['daily']} weekly={after['weekly']}")
    if after != before:
        sys.exit("ABORT CHECK: the Korean topics do not reach the same readers as before; keep EMAIL_SEGMENT_ID_KO set")
    print("counts match. Next: unset EMAIL_SEGMENT_ID_KO in GitHub and the worker.")


def cmd_rollback_ko(client, segment, args):
    ko_segment, shared, own = _ko_ids()
    ko_contacts = client.contacts(ko_segment)
    marks, current = {}, {}
    for c in ko_contacts:
        props = (client.contact(c["id"]).get("properties") or {})
        edition = props.get("edition")
        marks[c["id"]] = edition.get("value") if isinstance(edition, dict) else edition
        if marks[c["id"]] == "ko":
            current[c["id"]] = client.contact_topics(c["id"])
    steps = resend_topics.plan_rollback("ko", ko_contacts, marks, current, shared, own)
    print(f"rollback: {len(steps)} migrated Korean readers")
    if not args.apply:
        print("dry run; run with apply to roll back")
        return
    for s in steps:
        client.set_contact_topics(s["id"], s["topics"])
        client.remove_from_segment(s["id"], segment)
    print("rolled back. Set EMAIL_SEGMENT_ID_KO again in GitHub and the worker.")


def cmd_cleanup(client, segment, args):
    for email in test_addresses(args.edition):
        r = client.call("DELETE", f"/contacts/{email}")
        print(f"delete {mask(email)}: {r.status_code}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["audit", "setup", "reconcile", "test-send", "cleanup", "migrate-ko", "rollback-ko"])
    ap.add_argument("--edition", choices=sorted(EDITION_TOPICS), default="ru")
    ap.add_argument("--apply", action="store_true", help="write (reconcile) or send (test-send)")
    args = ap.parse_args()
    key = os.environ.get("EMAIL_API_KEY", "").strip()
    segment = email_editions.own_segment("en")
    if not key or not segment:
        sys.exit("EMAIL_API_KEY and EMAIL_SEGMENT_ID are required")
    client = resend_topics.Resend(key)
    {"audit": cmd_audit, "setup": cmd_setup, "reconcile": cmd_reconcile,
     "test-send": cmd_test_send, "cleanup": cmd_cleanup,
     "migrate-ko": cmd_migrate_ko, "rollback-ko": cmd_rollback_ko}[args.action](client, segment, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
