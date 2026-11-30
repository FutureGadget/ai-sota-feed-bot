"""Resend contact-topic calls shared by the digest sender and the topic setup
workflow (``scripts/email_topics.py``).

A topic-routed edition (see ``email_editions``) shares the default segment with
every other reader. Before its broadcast goes out, ``reconcile_opt_outs`` makes
sure every contact in that segment has an explicit choice for the edition's
topic: a contact with none is set to ``opt_out``. It never opts anyone in, and
never changes a choice a reader already has, so it cannot add a recipient. That
makes the send safe whatever default Resend applies to contacts created before
the topic existed.
"""

from __future__ import annotations

import time
from typing import Callable, Iterable

import requests

API = "https://api.resend.com"
# Resend's per-team rate limit is a few requests per second.
SPACING_S = 0.6


class Resend:
    def __init__(self, api_key: str, session: requests.Session | None = None, sleep: Callable[[float], None] = time.sleep):
        self.api_key = api_key
        self.http = session or requests.Session()
        self.sleep = sleep

    def call(self, method: str, path: str, **kw) -> requests.Response:
        for attempt in range(3):
            r = self.http.request(
                method, f"{API}{path}", headers={"Authorization": f"Bearer {self.api_key}"}, timeout=30, **kw
            )
            self.sleep(SPACING_S)
            if r.status_code != 429:
                return r
            self.sleep(1.5 * (attempt + 1))
        return r

    def _pages(self, path: str, params: dict | None = None) -> Iterable[dict]:
        params = dict(params or {}, limit=100)
        while True:
            r = self.call("GET", path, params=params)
            r.raise_for_status()
            body = r.json()
            data = body.get("data") or []
            yield from data
            if not body.get("has_more") or not data:
                return
            params["after"] = data[-1]["id"]

    def contacts(self, segment_id: str) -> list[dict]:
        return list(self._pages("/contacts", {"segment_id": segment_id}))

    def topics(self) -> list[dict]:
        return list(self._pages("/topics"))

    def contact_topics(self, contact_id: str) -> dict[str, str]:
        """topic id -> 'opt_in' / 'opt_out' for the choices Resend reports."""
        return {t["id"]: t.get("subscription", "") for t in self._pages(f"/contacts/{contact_id}/topics")}

    def set_contact_topics(self, contact_id: str, choices: dict[str, str]) -> None:
        # The HTTP API takes a bare array (the SDKs wrap it in `topics`).
        r = self.call(
            "PATCH",
            f"/contacts/{contact_id}/topics",
            json=[{"id": t, "subscription": s} for t, s in choices.items()],
        )
        if not r.ok:
            raise RuntimeError(f"resend topic update failed: {r.status_code} {r.text[:200]}")


def reconcile_opt_outs(
    client: Resend, segment_id: str, topic_ids: Iterable[str], dry_run: bool = False, force: bool = False
) -> dict:
    """Give every contact in ``segment_id`` an explicit choice for each topic:
    ``opt_out`` where Resend reports none. With ``force``, also write ``opt_out``
    where Resend reports an opt-out (which may only be the topic's default), so
    the choice is stored on the contact. Opted-in contacts are never changed.
    Returns counts and, per topic, the contacts opted in (who will receive that
    topic's broadcast)."""
    topic_ids = [t for t in topic_ids if t]
    stats = {"contacts": 0, "set_opt_out": 0, "opted_in": {t: [] for t in topic_ids}}
    for contact in client.contacts(segment_id):
        if contact.get("unsubscribed"):
            continue
        stats["contacts"] += 1
        current = client.contact_topics(contact["id"])
        missing = {t: "opt_out" for t in topic_ids if (current.get(t) != "opt_in" if force else t not in current)}
        if missing:
            stats["set_opt_out"] += 1
            if not dry_run:
                client.set_contact_topics(contact["id"], missing)
        for t in topic_ids:
            if current.get(t) == "opt_in":
                stats["opted_in"][t].append(contact.get("email", ""))
    return stats
