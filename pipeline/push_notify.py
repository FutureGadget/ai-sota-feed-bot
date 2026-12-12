#!/usr/bin/env python3
"""Web Push for the installed app: find what changed, push each reader at most once.

The deploy workflow starts it as its last step
(``.github/workflows/push-notify.yml``), so a tapped push opens a page that is
already live. Spec:
docs/product-specs/push-notifications.md.

Events, each behind a per-reader switch:
  front      a story newly enters the first stories of the default Brief
  watch      a new story about a topic the reader watches (data/watch/index.json)
  storyline  a followed storyline gets a new item (data/storylines/index.json)
  daily      the daily recap's date changed
  weekly     the weekly recap's week changed

Per reader and run, everything new folds into at most one push: the first event
by kind (front page first), then "And N more". Quiet hours in the reader's time zone and a daily
cap hold events for the next push the reader can get.

Subscriptions and this job's cursor live only in R2, never in git:
  push/subs/<sha256(endpoint)>.json   one per subscription, written by api/push.js
  push/state.json                     this job's cursor, written only here

The first run only records the cursor, so launch pushes no backlog. The state
is written before anything is sent: a crash mid-send loses pushes rather than
repeating them.

Secrets-gated: without VAPID_PRIVATE_KEY or the R2 credentials it logs
``push_skipped`` and exits 0.

Usage:
    python3 pipeline/push_notify.py            # send
    python3 pipeline/push_notify.py --dry-run  # read R2, print what would go out, write and send nothing
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
try:
    from . import build_localized_feed, card_store, locales, story_store
except ImportError:
    import build_localized_feed
    import card_store
    import locales
    import story_store
from publish import publish_follows  # noqa: E402

CONFIG_PATH = ROOT / "config" / "push.yaml"
WEB = ROOT / "web"
DATA = ROOT / "data"
SUBS_PREFIX = "push/subs/"
STATE_KEY = "push/state.json"

# Highest first. The front page is at most five stories and the site's own
# pick of the day, so it leads; a watched topic matches every new story about it.
KIND_ORDER = ("front", "storyline", "watch", "daily", "weekly")
# The reader's switch (api/push.js TRIGGERS) for each kind.
KIND_TRIGGER = {"storyline": "storylines", "watch": "watch", "front": "front", "daily": "recaps", "weekly": "recaps"}
# config/ui/<code>.json key for each kind's notification heading.
KIND_HEADING = {
    "storyline": "push.noteStoryline",
    "watch": "push.noteWatch",
    "front": "push.noteFront",
    "daily": "push.noteDaily",
    "weekly": "push.noteWeekly",
}
TOLD_DAYS = 3


@dataclass(frozen=True)
class Config:
    daily_cap: int = 8
    quiet_start_hour: int = 22
    quiet_end_hour: int = 7
    held_max_hours: int = 24
    ttl_seconds: int = 21600
    front_page_size: int = 5
    front_seen_days: int = 3
    vapid_subject: str = "https://www.llm-digest.com"


def load_config(path: Path = CONFIG_PATH) -> Config:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    known = {k: raw[k] for k in Config.__dataclass_fields__ if k in raw}
    return Config(**known)


@dataclass(frozen=True)
class Event:
    """Something new this run, in English; localized per reader at delivery."""

    kind: str
    id: str  # what the reader is told about; never pushed to them twice
    site_path: str  # English page; Site.path localizes it
    title: str  # English text; Site.text localizes it by text_key
    text_key: str
    rank: int = 0  # order within the kind
    topic: str = ""  # the watch or storyline slug that targets it
    label: str = ""  # the watch label or storyline name


@dataclass(frozen=True)
class Inputs:
    """What the site shows now, read from the deployed checkout."""

    front: list[dict]  # [{sid, url, title}] in home order, the first front_page_size
    watches: list[dict]  # publish_follows.moved_watches(cursor)
    latest_watch: str
    storylines: list[dict]  # publish_follows.moved_storylines(cursor), each with latest_url
    latest_storyline: str
    daily: dict | None  # {date, text}
    weekly: dict | None  # {week, text}


@dataclass
class Site:
    """Which pages exist and the translated text for each language."""

    exists: Callable[[str], bool]
    texts: dict[str, dict[str, str]] = field(default_factory=dict)
    ui: dict[str, dict[str, str]] = field(default_factory=dict)

    def path(self, locale: str, site_path: str) -> str:
        localized = locales.path(locale, site_path)
        if self.exists(localized):
            return localized
        if self.exists(site_path):
            return site_path
        return locales.path(locale, "/")

    def text(self, locale: str, key: str, english: str) -> str:
        return self.texts.get(locale, {}).get(key) or english

    def say(self, locale: str, key: str, **values: Any) -> str:
        text = self.ui.get(locale, {}).get(key) or self.ui[locales.DEFAULT][key]
        for name, value in values.items():
            text = text.replace("{" + name + "}", str(value))
        return text


# --------------------------------------------------------------------------- #
# Detection: state + inputs -> events and the next cursor
# --------------------------------------------------------------------------- #
def _iso(at: datetime) -> str:
    return at.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def detect(state: dict, inputs: Inputs, now: datetime, cfg: Config) -> tuple[list[Event], dict]:
    """New events since the cursor in ``state``, and the cursor after them.

    A cursor that is missing is recorded without events, so the first run (and
    a new kind) never pushes backlog.
    """
    events: list[Event] = []
    cursor: dict[str, Any] = {}

    seen_floor = now - timedelta(days=cfg.front_seen_days)
    seen = {
        sid: at for sid, at in (state.get("front_seen") or {}).items()
        if (_parse_time(at) or seen_floor) > seen_floor
    }
    if "front_seen" in state:
        for rank, item in enumerate(inputs.front):
            if item["sid"] not in seen:
                events.append(Event(
                    kind="front", id=f"story:{item['sid']}", site_path=f"/story/{item['sid']}",
                    title=item["title"], text_key=item["url"], rank=rank,
                ))
    for item in inputs.front:
        seen.setdefault(item["sid"], _iso(now))
    cursor["front_seen"] = seen

    if state.get("watch_through"):
        for entity in inputs.watches:
            for rank, item in enumerate(entity["items"][: publish_follows.WATCH_ITEMS_PER_TOPIC]):
                events.append(Event(
                    kind="watch", id=f"story:{item['sid']}", site_path=f"/story/{item['sid']}",
                    title=item["title"], text_key=story_store.norm_url(item.get("url")), rank=rank,
                    topic=entity["slug"], label=entity["label"],
                ))
    cursor["watch_through"] = max(str(state.get("watch_through") or ""), inputs.latest_watch)

    if state.get("storylines_through"):
        for rank, row in enumerate(inputs.storylines):
            events.append(Event(
                kind="storyline", id=f"storyline:{row['slug']}:{row['last_updated']}",
                site_path=f"/storyline/{row['slug']}", title=str(row.get("latest_title") or row["label"]),
                text_key=story_store.norm_url(row.get("latest_url")), rank=rank,
                topic=row["slug"], label=str(row.get("label") or row["slug"]),
            ))
    cursor["storylines_through"] = max(str(state.get("storylines_through") or ""), inputs.latest_storyline)

    for kind, recap, field_name in (("daily", inputs.daily, "date"), ("weekly", inputs.weekly, "week")):
        current = recap[field_name] if recap else ""
        if recap and state.get(kind) and state[kind] != current:
            events.append(Event(
                kind=kind, id=f"{kind}:{current}", site_path=f"/{kind}/{current}",
                title=recap["text"], text_key=f"{kind}:{current}",
            ))
        cursor[kind] = current or state.get(kind, "")
    return events, cursor


# --------------------------------------------------------------------------- #
# Delivery: one reader's events -> at most one push
# --------------------------------------------------------------------------- #
def wants(sub: dict, kind: str, topic: str = "") -> bool:
    """Whether the reader's switches, Watchlist and follows ask for this now."""
    if sub["prefs"].get(KIND_TRIGGER[kind]) is False:
        return False
    if kind == "watch":
        return topic in sub["watch"]
    if kind == "storyline":
        return topic in sub["follows"]
    return True


def note(site: Site, event: Event, locale: str, now: datetime) -> dict:
    """The event as this reader will read it, kept as is while it is held."""
    name = site.text(locale, f"storyline:{event.topic}", event.label) if event.kind == "storyline" else event.label
    return {
        "id": event.id,
        "kind": event.kind,
        "topic": event.topic,
        "rank": event.rank,
        "heading": site.say(locale, KIND_HEADING[event.kind], topic=event.label, name=name),
        "text": site.text(locale, event.text_key, event.title),
        "url": site.path(locale, event.site_path),
        "at": _iso(now),
    }


def fold(notes: list[dict], site: Site, locale: str) -> dict:
    """One push for several notes: the first by kind and rank, then "And N more"."""
    ordered = sorted(notes, key=lambda n: (KIND_ORDER.index(n["kind"]), n["rank"], n["at"]))
    top, more = ordered[0], len(ordered) - 1
    body = top["text"]
    if more:
        key = "push.noteMoreOne" if more == 1 else "push.noteMoreMany"
        body = f"{body}\n{site.say(locale, key, n=more)}"
    return {"title": top["heading"], "body": body, "url": f"{top['url']}?from=push"}


def is_quiet(hour: int, cfg: Config) -> bool:
    start, end = cfg.quiet_start_hour, cfg.quiet_end_hour
    return start <= hour < end if start < end else hour >= start or hour < end


def reader_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def plan(sub: dict, sub_state: dict, notes: list[dict], now: datetime, cfg: Config,
         site: Site) -> tuple[dict | None, dict]:
    """This reader's push for the run (or None) and their state after it."""
    local = now.astimezone(reader_zone(sub.get("time_zone") or "UTC"))
    day = local.date().isoformat()
    sent = int(sub_state.get("sent") or 0) if sub_state.get("day") == day else 0
    told_floor = now - timedelta(days=TOLD_DAYS)
    told = {
        nid: at for nid, at in (sub_state.get("told") or {}).items()
        if (_parse_time(at) or told_floor) > told_floor
    }
    held_floor = now - timedelta(hours=cfg.held_max_hours)
    # One note per id; a story that is both watched and on the front page is
    # told as the front-page one. A held note is checked against the switches
    # again, since the reader may have turned its trigger off overnight.
    pending: dict[str, dict] = {}
    for n in [*(sub_state.get("held") or []), *notes]:
        fresh = (_parse_time(n.get("at")) or held_floor) > held_floor
        if not fresh or n["id"] in told or not wants(sub, n["kind"], n.get("topic", "")):
            continue
        kept = pending.get(n["id"])
        if kept is None or KIND_ORDER.index(n["kind"]) < KIND_ORDER.index(kept["kind"]):
            pending[n["id"]] = n
    state = {"day": day, "sent": sent, "held": [], "told": told}
    if sub["prefs"].get("paused") or not pending:
        return None, state
    if is_quiet(local.hour, cfg) or sent >= cfg.daily_cap:
        return None, {**state, "held": list(pending.values())}
    told.update({nid: _iso(now) for nid in pending})
    return fold(list(pending.values()), site, sub["locale"]), {**state, "sent": sent + 1}


@dataclass(frozen=True)
class Delivery:
    key: str
    sub: dict
    payload: dict


def step(state: dict, subs: dict[str, dict], inputs: Inputs, site: Site, now: datetime,
         cfg: Config) -> tuple[dict, list[Delivery], list[Event]]:
    """The whole run without I/O: the next state, the pushes to send, the events."""
    events, cursor = detect(state, inputs, now, cfg)
    previous = state.get("subs") or {}
    next_subs: dict[str, dict] = {}
    deliveries: list[Delivery] = []
    for key, sub in sorted(subs.items()):
        notes = [note(site, e, sub["locale"], now) for e in events if wants(sub, e.kind, e.topic)]
        payload, sub_state = plan(sub, previous.get(key) or {}, notes, now, cfg, site)
        next_subs[key] = sub_state
        if payload:
            deliveries.append(Delivery(key, sub, payload))
    return {"v": 1, "updated_at": _iso(now), **cursor, "subs": next_subs}, deliveries, events


# --------------------------------------------------------------------------- #
# Shell: inputs from the checkout, R2, the push services
# --------------------------------------------------------------------------- #
def parse_subscription(raw: Any) -> dict | None:
    """A record api/push.js wrote, or None for anything else in the prefix."""
    if not isinstance(raw, dict):
        return None
    keys = raw.get("keys") or {}
    if not str(raw.get("endpoint") or "").startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        return None
    prefs = raw.get("prefs") if isinstance(raw.get("prefs"), dict) else {}
    return {
        "endpoint": raw["endpoint"],
        "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
        "locale": raw.get("locale") if raw.get("locale") in locales.LOCALES else locales.DEFAULT,
        "time_zone": str(raw.get("time_zone") or "UTC"),
        "prefs": prefs,
        "watch": [s for s in raw.get("watch") or [] if isinstance(s, str)],
        "follows": [s for s in raw.get("follows") or [] if isinstance(s, str)],
    }


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _recap(kind: str, id_field: str) -> dict | None:
    latest = _read_json(DATA / kind / "latest.json")
    if not isinstance(latest, dict) or not latest.get(id_field):
        return None
    highlights = latest.get("highlights") or []
    return {id_field: latest[id_field], "text": str(highlights[0] if highlights else latest.get("title") or "")}


# The seats of the Brief's composed first twelve (lib/reader-order.js).
FRONT_SEATS = frozenset({"changed", "new", "proven", "fill"})


def front_page(items: list[dict], size: int) -> list[dict]:
    """The first ``size`` stories of the home Brief that hold a composed seat.

    A card without reader labels has no seat. While no card is labelled the
    Brief is newest first, so every arrival would lead it; none of those is a
    front-page event.
    """
    front = []
    for item in items:
        if len(front) == size:
            break
        if item.get("reader_seat") not in FRONT_SEATS or not item.get("url"):
            continue
        front.append({"sid": story_store.story_sid(item["url"]), "url": story_store.norm_url(item["url"]),
                      "title": str(item.get("title") or "")})
    return front


def load_inputs(state: dict, now: datetime, cfg: Config) -> Inputs:
    feed = build_localized_feed.fetch_english_feed(build_localized_feed.home_params(now))
    front = front_page(feed.get("items") or [], cfg.front_page_size)
    storylines = []
    if state.get("storylines_through"):
        for row in publish_follows.moved_storylines(state["storylines_through"]):
            thread = _read_json(DATA / "storylines" / f"{row['slug']}.json") or {}
            days = thread.get("days") or [{}]
            items = days[-1].get("items") or [{}]
            storylines.append({**row, "latest_url": items[-1].get("url") or ""})
    return Inputs(
        front=front,
        watches=publish_follows.moved_watches(state["watch_through"]) if state.get("watch_through") else [],
        latest_watch=publish_follows.latest_watch_update(),
        storylines=storylines,
        latest_storyline=publish_follows.latest_storyline_update(),
        daily=_recap("daily", "date"),
        weekly=_recap("weekly", "week"),
    )


def load_site(inputs: Inputs) -> Site:
    texts: dict[str, dict[str, str]] = {}
    for code in locales.others(locales.DEFAULT):
        cards = card_store.load(card_store.store_path(ROOT, code), code)["cards"]
        mine = {key: str(entry.get("title") or "") for key, entry in cards.items()}
        for row in inputs.storylines:
            label = (_read_json(DATA / "i18n" / code / "storyline" / f"{row['slug']}.json") or {}).get("label")
            if label:
                mine[f"storyline:{row['slug']}"] = str(label)
        for kind, recap, field_name in (("daily", inputs.daily, "date"), ("weekly", inputs.weekly, "week")):
            if recap:
                page = _read_json(DATA / "i18n" / code / kind / f"{recap[field_name]}.json") or {}
                highlights = page.get("highlights") or []
                text = highlights[0] if highlights else page.get("title")
                if text:
                    mine[f"{kind}:{recap[field_name]}"] = str(text)
        texts[code] = mine
    return Site(
        exists=lambda site_path: (WEB / f"{site_path.strip('/')}.html").is_file(),
        texts=texts,
        ui={code: locales.ui(code) for code in locales.LOCALES},
    )


class R2Store:
    """push/ in the site's R2 bucket, through the AWS CLI (as scripts/r2_sync.py)."""

    def __init__(self, account_id: str, bucket: str, access_key: str, secret_key: str):
        self.bucket = bucket
        self.endpoint = f"https://{account_id}.r2.cloudflarestorage.com"
        self.env = {
            **os.environ,
            "AWS_ACCESS_KEY_ID": access_key,
            "AWS_SECRET_ACCESS_KEY": secret_key,
            "AWS_EC2_METADATA_DISABLED": "true",
        }

    def _aws(self, *args: str, check: bool = True, api: str = "s3") -> subprocess.CompletedProcess:
        return subprocess.run(
            ["aws", api, "--endpoint-url", self.endpoint, "--region", "auto", *args],
            env=self.env, capture_output=True, text=True, check=check,
        )

    def subscriptions(self) -> dict[str, dict]:
        with tempfile.TemporaryDirectory() as tmp:
            self._aws("cp", "--recursive", f"s3://{self.bucket}/{SUBS_PREFIX}", tmp)
            out = {}
            for path in sorted(Path(tmp).glob("*.json")):
                sub = parse_subscription(_read_json(path))
                if sub:
                    out[f"{SUBS_PREFIX}{path.name}"] = sub
            return out

    def read_state(self) -> dict:
        """The cursor, or {} only when it truly does not exist yet.

        Any other failure raises: an empty state would bootstrap and overwrite
        every reader's held events, told set and daily count.
        """
        head = self._aws("head-object", "--bucket", self.bucket, "--key", STATE_KEY, check=False, api="s3api")
        if head.returncode != 0:
            if "404" in head.stderr or "Not Found" in head.stderr or "NoSuchKey" in head.stderr:
                return {}
            raise RuntimeError(f"push state read failed: {head.stderr.strip()[:300]}")
        state = json.loads(self._aws("cp", f"s3://{self.bucket}/{STATE_KEY}", "-").stdout)
        if not isinstance(state, dict):
            raise RuntimeError("push state is not a JSON object")
        return state

    def write_state(self, state: dict) -> None:
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, separators=(",", ":"))
        try:
            self._aws("cp", f.name, f"s3://{self.bucket}/{STATE_KEY}", "--content-type", "application/json")
        finally:
            os.unlink(f.name)

    def delete(self, key: str) -> None:
        self._aws("rm", f"s3://{self.bucket}/{key}", check=False)


def webpush_sender(private_key: str, cfg: Config) -> Callable[[dict, dict], int]:
    """send(sub, payload) -> the push service's HTTP status, 0 when unreachable,
    or UNUSABLE when the stored keys cannot encrypt a message."""
    import requests
    from pywebpush import WebPushException, webpush

    def send(sub: dict, payload: dict) -> int:
        try:
            webpush(
                subscription_info={"endpoint": sub["endpoint"], "keys": sub["keys"]},
                data=json.dumps(payload, ensure_ascii=False),
                vapid_private_key=private_key,
                # webpush() writes aud and exp into this dict for the endpoint's
                # origin, so a shared dict would sign later pushes for the wrong service.
                vapid_claims={"sub": cfg.vapid_subject},
                ttl=cfg.ttl_seconds,
                timeout=15,
            )
            return 201
        except WebPushException as exc:
            return exc.response.status_code if exc.response is not None else 0
        except requests.RequestException:
            return 0
        except Exception:
            # A p256dh that is not a point on P-256 fails inside the
            # encryption; one such record must not end the run for the rest.
            return UNUSABLE

    return send


UNUSABLE = -1
# The push service says the subscription is gone, or it can never be sent to.
GONE = (404, 410, UNUSABLE)


def deliver(deliveries: list[Delivery], send: Callable[[dict, dict], int], delete: Callable[[str], None]) -> dict:
    counts = {"sent": 0, "failed": 0, "pruned": 0}
    for d in deliveries:
        status = send(d.sub, d.payload)
        if 200 <= status < 300:
            counts["sent"] += 1
            continue
        counts["failed"] += 1
        if status in GONE:
            delete(d.key)
            counts["pruned"] += 1
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="read R2, print, write and send nothing")
    args = parser.parse_args(argv)

    private_key = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    r2 = {name: os.environ.get(name, "").strip()
          for name in ("CLOUDFLARE_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")}
    missing = [name for name, value in r2.items() if not value]
    if not private_key and not args.dry_run:
        missing.insert(0, "VAPID_PRIVATE_KEY")
    if missing:
        print(f"push_skipped reason=missing_env names={','.join(missing)}")
        return 0

    cfg = load_config()
    now = datetime.now(timezone.utc)
    store = R2Store(r2["CLOUDFLARE_ACCOUNT_ID"], os.environ.get("R2_BUCKET", "llm-digest-data"),
                    r2["R2_ACCESS_KEY_ID"], r2["R2_SECRET_ACCESS_KEY"])
    state = store.read_state()
    subs = store.subscriptions()
    inputs = load_inputs(state, now, cfg)
    next_state, deliveries, events = step(state, subs, inputs, load_site(inputs), now, cfg)
    held = sum(len(s["held"]) for s in next_state["subs"].values())
    print(f"push_run subs={len(subs)} events={len(events)} bootstrap={int(not state)} deliveries={len(deliveries)}")

    if args.dry_run:
        for d in deliveries:
            print(f"push_would_send locale={d.sub['locale']} payload={json.dumps(d.payload, ensure_ascii=False)}")
        print(f"push_sent=0 push_failed=0 push_pruned=0 push_held={held} dry_run=1")
        return 0

    store.write_state(next_state)
    counts = deliver(deliveries, webpush_sender(private_key, cfg), store.delete)
    print(f"push_sent={counts['sent']} push_failed={counts['failed']} push_pruned={counts['pruned']} push_held={held}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
