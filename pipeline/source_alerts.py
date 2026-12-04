from __future__ import annotations

import html
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import requests

try:
    from sources_config import load_sources
except ImportError:  # imported as pipeline.<module>
    from pipeline.sources_config import load_sources

ROOT = Path(__file__).resolve().parents[1]
CIRCUIT_FILE = ROOT / "data" / "health" / "circuit_breaker.json"
ALERTS_STATE_FILE = ROOT / "data" / "health" / "alerts_state.json"
ALERTS_OUT_FILE = ROOT / "data" / "health" / "latest_alerts.json"
RUNS_FILE = ROOT / "data" / "health" / "ingest_runs.jsonl"
X_DIR = ROOT / "data" / "browsed" / "x"

OPEN_TOO_LONG_HOURS = 12
REPEAT_ALERT_COOLDOWN_HOURS = 12

# A source whose runs succeed but return nothing never trips the circuit
# breaker: claude_blog collected 0 items for two months after the blog moved.
ZERO_YIELD_HOURS = 72
# X accounts often go a week or two without posting, and an x_watch source
# only reads the last few days of posts, so quiet is normal there. A Skill
# Radar launch stays an item for a week, so two empty weeks mean the radar or
# its thresholds broke, not a quiet ecosystem.
ZERO_YIELD_HOURS_BY_TYPE = {"x_watch": 24 * 14, "skill_launches": 24 * 14}
# The x-watch routine runs in the owner's Chrome several times a day and
# writes one file per UTC day with new posts. When it stops, every X account
# goes quiet at once, so the routine gets its own, shorter check.
X_ROUTINE_STALE_DAYS = 2
ZERO_YIELD_REMIND_HOURS = 24 * 7


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d
    except Exception:
        return None


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def load_json(path: Path, default: dict):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def build_alerts() -> tuple[list[dict], dict]:
    circuit = load_json(CIRCUIT_FILE, {"sources": {}})
    state = load_json(ALERTS_STATE_FILE, {"sources": {}})

    alerts = []
    tnow = now_utc()
    next_state = {"generated_at": tnow.isoformat(), "sources": {}}

    for src, row in circuit.get("sources", {}).items():
        cur_state = row.get("state", "closed")
        open_until = parse_ts(row.get("open_until"))
        prev = state.get("sources", {}).get(src, {})
        prev_state = prev.get("last_state", "closed")
        last_alerted = parse_ts(prev.get("last_alerted_at"))

        source_entry = {
            "last_state": cur_state,
            "last_open_until": row.get("open_until"),
            "last_alerted_at": prev.get("last_alerted_at"),
        }

        if cur_state == "open" and prev_state != "open":
            alerts.append(
                {
                    "kind": "opened_now",
                    "severity": "critical",
                    "source": src,
                    "open_until": row.get("open_until"),
                    "reason": row.get("reason"),
                }
            )
            source_entry["last_alerted_at"] = tnow.isoformat()

        elif cur_state == "open" and open_until is not None:
            long_open = (open_until - tnow).total_seconds() / 3600.0 > OPEN_TOO_LONG_HOURS
            cooldown_ok = (
                last_alerted is None
                or (tnow - last_alerted).total_seconds() / 3600.0 >= REPEAT_ALERT_COOLDOWN_HOURS
            )
            if long_open and cooldown_ok:
                alerts.append(
                    {
                        "kind": "still_open_too_long",
                        "severity": "warning",
                        "source": src,
                        "open_until": row.get("open_until"),
                        "reason": row.get("reason"),
                    }
                )
                source_entry["last_alerted_at"] = tnow.isoformat()

        next_state["sources"][src] = source_entry

    return alerts, next_state


def load_runs() -> list[dict]:
    if not RUNS_FILE.exists():
        return []
    runs = []
    for line in RUNS_FILE.read_text(encoding="utf-8").splitlines():
        try:
            runs.append(json.loads(line))
        except Exception:
            continue
    return runs


def zero_yield_hours(source: dict) -> int:
    return ZERO_YIELD_HOURS_BY_TYPE.get(source.get("type", "rss"), ZERO_YIELD_HOURS)


def zero_yield_alerts(runs: list[dict], sources: dict[str, int], tnow: datetime) -> list[dict]:
    """Configured sources whose latest run succeeded with 0 items and that
    have returned nothing for at least their window (``sources`` maps each
    source name to its window in hours).

    ``runs`` is ingest_runs.jsonl in append (time) order. Skipped runs
    (cooldown, open circuit) say nothing about yield and are ignored; a failed
    run neither resets nor extends the streak, and a source whose latest run
    failed is left to the circuit-breaker alerts.
    """
    wanted = set(sources)
    by_source: dict[str, list[dict]] = {}
    for r in runs:
        src = r.get("source")
        if src in wanted and not str(r.get("status", "")).startswith("skipped"):
            by_source.setdefault(src, []).append(r)

    alerts = []
    for src in sources:
        rows = by_source.get(src) or []
        if not rows or rows[-1].get("status") != "ok" or rows[-1].get("items"):
            continue
        zero_since, zero_runs, last_item_at = None, 0, None
        for r in reversed(rows):
            if r.get("status") != "ok":
                continue
            if r.get("items"):
                last_item_at = r.get("ts")
                break
            zero_since = r.get("ts")
            zero_runs += 1
        since = parse_ts(zero_since)
        if since is None or (tnow - since).total_seconds() / 3600.0 < sources[src]:
            continue
        alert = {
            "kind": "zero_yield",
            "severity": "warning",
            "source": src,
            "url": rows[-1].get("url"),
            "zero_since": zero_since,
            "zero_runs": zero_runs,
            "last_item_at": last_item_at,
        }
        alert["message"] = _zero_yield_line(alert, tnow)
        alerts.append(alert)
    return alerts


def x_routine_alert(tnow: datetime) -> list[dict]:
    """Flag the x-watch routine when its newest day file is
    X_ROUTINE_STALE_DAYS or more UTC days old."""
    days = sorted(p.stem for p in X_DIR.glob("*.json")) if X_DIR.exists() else []
    if not days:
        return []
    gap = (tnow.date() - datetime.strptime(days[-1], "%Y-%m-%d").date()).days
    if gap < X_ROUTINE_STALE_DAYS:
        return []
    return [
        {
            "kind": "zero_yield",
            "severity": "warning",
            "source": "x-watch routine",
            "last_item_at": days[-1],
            "message": (
                f"x-watch routine: no X posts saved for {gap} days (newest file "
                f"data/browsed/x/{days[-1]}.json). It needs the owner's Mac awake with Chrome open."
            ),
        }
    ]


def due_zero_yield(alerts: list[dict], prev: dict, tnow: datetime) -> tuple[list[dict], dict]:
    """Split current zero-yield sources into those to email now and the next
    state. A source is due when it is new to the list or its last email is
    ZERO_YIELD_REMIND_HOURS old; a source that yields again drops out, so a
    later relapse alerts at once."""
    due, state = [], {}
    for a in alerts:
        alerted = parse_ts((prev.get(a["source"]) or {}).get("alerted_at"))
        state[a["source"]] = {"alerted_at": alerted.isoformat() if alerted else None}
        if alerted is None or (tnow - alerted).total_seconds() / 3600.0 >= ZERO_YIELD_REMIND_HOURS:
            due.append(a)
    return due, state


def _zero_yield_line(a: dict, tnow: datetime) -> str:
    days = (tnow - parse_ts(a["zero_since"])).total_seconds() / 86400.0
    last = f"last item {a['last_item_at'][:10]}" if a.get("last_item_at") else "no item since the run log began"
    return f"{a['source']}: 0 items in {a['zero_runs']} runs over {days:.0f} days ({last}). {a.get('url') or ''}".strip()


def send_zero_yield_email(due: list[dict]) -> bool:
    """Email the due zero-yield sources to EMAIL_TEST_TO through Resend.
    Returns True only when Resend accepted the email; never raises."""
    api_key = os.getenv("EMAIL_API_KEY", "").strip()
    from_addr = os.getenv("EMAIL_FROM", "").strip()
    to = os.getenv("EMAIL_TEST_TO", "").strip()
    if not (api_key and from_addr and to):
        print("zero_yield_email_skipped=true reason=not_configured")
        return False
    lines = [a["message"] for a in due]
    intro = (
        f"These feed sources run without errors but have returned no items for "
        f"{ZERO_YIELD_HOURS // 24}+ days ({ZERO_YIELD_HOURS_BY_TYPE['x_watch'] // 24}+ for X accounts). "
        f"The site, path or feed may have moved."
    )
    payload = {
        "from": from_addr,
        "to": [to],
        "subject": f"Feed alert: {len(due)} source(s) stopped returning items",
        "text": "\n".join([intro, ""] + [f"- {ln}" for ln in lines]),
        "html": "<p>" + html.escape(intro) + "</p><ul>"
        + "".join(f"<li>{html.escape(ln)}</li>" for ln in lines)
        + "</ul>",
    }
    try:
        r = requests.post(
            "https://api.resend.com/emails",
            headers={"Authorization": f"Bearer {api_key}"},
            json=payload,
            timeout=30,
        )
        r.raise_for_status()
    except Exception as exc:
        print(f"zero_yield_email_failed=true error={str(exc)[:200]}")
        return False
    print(f"zero_yield_email_sent=true sources={len(due)}")
    return True


def format_alert_text(alerts: list[dict]) -> str:
    lines = ["⚠️ AI Feed Source Alert"]
    for a in alerts:
        detail = (
            a["message"]
            if a["kind"] == "zero_yield"
            else f"reason={a.get('reason')}, open_until={a.get('open_until')}"
        )
        lines.append(f"- [{a.get('severity','info')}/{a['kind']}] {a['source']} ({detail})")
    return "\n".join(lines)


def main() -> None:
    prev_zero = load_json(ALERTS_STATE_FILE, {}).get("zero_yield", {})
    alerts, next_state = build_alerts()

    tnow = now_utc()
    windows = {s["name"]: zero_yield_hours(s) for s in load_sources()}
    zero = zero_yield_alerts(load_runs(), windows, tnow) + x_routine_alert(tnow)
    due, zero_state = due_zero_yield(zero, prev_zero, tnow)
    if due and send_zero_yield_email(due):
        for a in due:
            zero_state[a["source"]]["alerted_at"] = tnow.isoformat()
    next_state["zero_yield"] = zero_state
    alerts.extend(due)

    save_json(ALERTS_STATE_FILE, next_state)
    save_json(
        ALERTS_OUT_FILE,
        {"generated_at": now_utc().isoformat(), "count": len(alerts), "alerts": alerts},
    )

    print(f"alerts_count={len(alerts)}")
    if alerts:
        print(format_alert_text(alerts))


if __name__ == "__main__":
    main()
