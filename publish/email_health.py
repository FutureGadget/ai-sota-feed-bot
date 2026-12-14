"""Daily email health check: emails the owner only when a send went wrong.

Run from .github/workflows/feed-ops-summary.yml (12:30 UTC), so it also runs
on a day when the cron-job.org ticker never started email-digest.yml. It reads
Resend only and changes nothing there.

A problem is any of:
  - an edition that sent a daily brief in the week before stopped: no
    "Daily brief" broadcast for it in the last WINDOW_HOURS hours
  - the same for the weekly recap, checked on Saturdays (UTC), after the
    Friday 23:00 UTC send
  - a broadcast from the window that never finished sending
  - bounces, spam complaints or failed deliveries in the window

With no problem it prints one summary line and sends nothing. With problems it
sends one email to EMAIL_TEST_TO. It never raises and always exits 0: a broken
check must not fail the ops summary it rides on. The repository is public, so
the logs hold counts and edition names only, never addresses.
"""

from __future__ import annotations

import html
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import requests

API = "https://api.resend.com"
# 23:00 UTC send, checked 12:30 UTC the next day, with room for a late run.
WINDOW_HOURS = 26
# Editions that sent in this span before the window are expected to send again.
DAILY_HISTORY_DAYS = 8
WEEKLY_HISTORY_DAYS = 22
# A broadcast still not "sent" this long after it was created is stuck.
STUCK_MINUTES = 60
SATURDAY = 5
MAX_PAGES = 5
# Delivery problems worth an email. delivery_delayed and suppressed are left
# out: a delay usually clears on its own, and a suppressed address is a reader
# who already bounced or complained once, which was reported then.
BAD_METRICS = ("bounced", "complained", "failed")

NAME_RE = re.compile(r"^(Daily brief|Weekly recap) — (\S+)(?: \[([^\]]+)\])?$")
KINDS = {"Daily brief": "daily", "Weekly recap": "weekly"}

Getter = Callable[[str, dict], dict]


def parse_name(name: str) -> tuple[str, str] | None:
    """(kind, edition) of a digest broadcast name, or None for any other
    broadcast ([TEST] sends, manual ones). The English 23:00 UTC edition has
    no label and reads as "en"."""
    m = NAME_RE.match(name or "")
    if not m:
        return None
    return KINDS[m.group(1)], (m.group(3) or "en")


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00").replace(" ", "T"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def when(row: dict) -> datetime | None:
    """When a broadcast went out, or was made when it has not."""
    return parse_ts(row.get("sent_at")) or parse_ts(row.get("scheduled_at")) or parse_ts(row.get("created_at"))


def resend_getter(api_key: str) -> Getter:
    def get(path: str, params: dict) -> dict:
        r = requests.get(f"{API}{path}", headers={"Authorization": f"Bearer {api_key}"}, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    return get


def list_broadcasts(get: Getter, since: datetime) -> list[dict]:
    """Broadcasts, newest first, back to ``since`` (or MAX_PAGES pages)."""
    rows: list[dict] = []
    params: dict[str, Any] = {"limit": 100}
    for _ in range(MAX_PAGES):
        body = get("/broadcasts", params)
        page = body.get("data") or []
        rows.extend(page)
        oldest = min((t for t in (parse_ts(r.get("created_at")) for r in page) if t), default=None)
        if not body.get("has_more") or not page or (oldest and oldest < since):
            break
        params = {"limit": 100, "after": page[-1].get("id")}
    return rows


def missing_editions(rows: list[dict], kind: str, now: datetime, history_days: int) -> list[str]:
    window_start = now - timedelta(hours=WINDOW_HOURS)
    history_start = now - timedelta(days=history_days)
    before: set[str] = set()
    recent: set[str] = set()
    for row in rows:
        parsed = parse_name(str(row.get("name") or ""))
        t = when(row)
        if not parsed or parsed[0] != kind or not t or row.get("status") == "draft":
            continue
        if t >= window_start:
            recent.add(parsed[1])
        elif t >= history_start:
            before.add(parsed[1])
    return sorted(before - recent)


def stuck_broadcasts(rows: list[dict], now: datetime) -> list[str]:
    window_start = now - timedelta(hours=WINDOW_HOURS)
    out = []
    for row in rows:
        created = parse_ts(row.get("created_at"))
        status = str(row.get("status") or "")
        if not created or created < window_start or status in ("sent", "draft"):
            continue
        if now - created >= timedelta(minutes=STUCK_MINUTES):
            out.append(f"{row.get('name') or 'A broadcast'} is still {status or 'unsent'}")
    return out


def delivery_problems(get: Getter, now: datetime, names: dict[str, str]) -> list[str]:
    body = get(
        "/emails/metrics",
        {
            "start_date": (now - timedelta(hours=WINDOW_HOURS)).isoformat(),
            "end_date": now.isoformat(),
            "metrics": ",".join(("sent",) + BAD_METRICS),
            "dimensions": "broadcast",
        },
    )
    out = []
    for row in body.get("data") or []:
        bad = {m: int(row.get(m) or 0) for m in BAD_METRICS}
        if not any(bad.values()):
            continue
        label = row.get("broadcast_name") or names.get(str(row.get("broadcast_id"))) or "Emails"
        counts = ", ".join(f"{n} {m}" for m, n in bad.items() if n)
        out.append(f"{label}: {counts} of {int(row.get('sent') or 0)} sent")
    return out


def find_problems(get: Getter, now: datetime) -> list[str]:
    problems: list[str] = []
    try:
        rows = list_broadcasts(get, now - timedelta(days=WEEKLY_HISTORY_DAYS))
    except Exception as exc:
        return [f"Could not read broadcasts from Resend: {str(exc)[:200]}"]
    for edition in missing_editions(rows, "daily", now, DAILY_HISTORY_DAYS):
        problems.append(f"No daily brief went out for the {edition} edition in the last {WINDOW_HOURS} hours")
    if now.weekday() == SATURDAY:
        for edition in missing_editions(rows, "weekly", now, WEEKLY_HISTORY_DAYS):
            problems.append(f"No weekly recap went out for the {edition} edition in the last {WINDOW_HOURS} hours")
    problems.extend(stuck_broadcasts(rows, now))
    names = {str(r.get("id")): str(r.get("name") or "") for r in rows}
    try:
        problems.extend(delivery_problems(get, now, names))
    except Exception as exc:
        problems.append(f"Could not read delivery metrics from Resend: {str(exc)[:200]}")
    return problems


def send_alert(problems: list[str], api_key: str, from_addr: str, to: str) -> bool:
    intro = (
        "Something went wrong with LLM Digest's newsletter sends in the last "
        f"{WINDOW_HOURS} hours. A missing edition can also mean that language has no readers left."
    )
    payload = {
        "from": from_addr,
        "to": [to],
        "subject": f"Email alert: {len(problems)} problem(s) with LLM Digest sends",
        "text": "\n".join([intro, ""] + [f"- {p}" for p in problems]),
        "html": "<p>" + html.escape(intro) + "</p><ul>"
        + "".join(f"<li>{html.escape(p)}</li>" for p in problems)
        + "</ul>",
    }
    try:
        r = requests.post(
            f"{API}/emails", headers={"Authorization": f"Bearer {api_key}"}, json=payload, timeout=30
        )
        r.raise_for_status()
    except Exception as exc:
        print(f"email_health_alert_failed=true error={str(exc)[:200]}")
        return False
    return True


def main(now: datetime | None = None, get: Getter | None = None) -> int:
    api_key = os.getenv("EMAIL_API_KEY", "").strip()
    from_addr = os.getenv("EMAIL_FROM", "").strip()
    to = os.getenv("EMAIL_TEST_TO", "").strip()
    if not (api_key and from_addr and to):
        print("email_health_skipped=true reason=not_configured")
        return 0
    now = now or datetime.now(timezone.utc)
    problems = find_problems(get or resend_getter(api_key), now)
    if not problems:
        print("email_health ok=true problems=0")
        return 0
    for p in problems:
        print(f"email_health_problem: {p}")
    sent = send_alert(problems, api_key, from_addr, to)
    print(f"email_health ok=false problems={len(problems)} alert_sent={str(sent).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
