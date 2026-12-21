"""Push alerts for live events (wickets by default; boundaries and results if a fan opts in).

Runs as a simulator listener, so only the instance that bowled the ball sends it: with two
instances behind Redis every alert still goes out exactly once. Sending happens in a
background task and can never delay or break the ball feed.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy import delete, select, update

from app.config import Settings
from app.models import PushSubscription, User
from app.services import webpush

log = logging.getLogger("krikbuzz.alerts")
MAX_FAILURES = 5
# preference key -> default when the fan never changed it
PREF_DEFAULTS = {"wicketAlerts": True, "boundaryAlerts": False, "matchAlerts": True}


def vapid_from(settings: Settings) -> webpush.Vapid | None:
    if not (settings.vapid_public_key and settings.vapid_private_key and settings.vapid_subject):
        return None
    return webpush.Vapid(
        settings.vapid_public_key, settings.vapid_private_key, settings.vapid_subject
    )


def alert_for(msg: dict) -> tuple[str, dict] | None:
    """Map a ball message to (preference key, notification payload), or None."""
    if msg.get("type") != "ball":
        return None
    s = msg["score"]
    team = msg["battingTeam"]
    line = f"{team} {s['runs']}/{s['wickets']} ({s['overs']} ov)"
    base = {"url": "/arena", "seq": msg["seq"], "matchId": msg["matchId"]}
    if msg.get("marker") == "match_end" and msg.get("result"):
        return "matchAlerts", {
            **base,
            "title": "Match result",
            "body": msg["result"],
            "tag": f"kb-result-{msg['game']}",
        }
    ev = msg.get("event")
    if ev == "WICKET" and msg.get("wicket"):
        w = msg["wicket"]
        body = f"{w['playerOut']['name']} {w['kind']} · bowler {msg['bowler']['name']} · {line}"
        return "wicketAlerts", {
            **base,
            "title": f"WICKET! {line}",
            "body": body,
            "tag": f"kb-wicket-{msg['seq']}",
        }
    if ev in ("FOUR", "SIX"):
        body = f"{msg['batter']['name']} off {msg['bowler']['name']} · {line}"
        return "boundaryAlerts", {
            **base,
            "title": f"{ev}! {msg['batter']['name']}",
            "body": body,
            "tag": f"kb-{ev.lower()}-{msg['seq']}",
        }
    return None


class PushAlerts:
    def __init__(self, sessionmaker, settings: Settings) -> None:
        self.sessionmaker = sessionmaker
        self.vapid = vapid_from(settings)
        self.tasks: set[asyncio.Task] = set()
        self.client = httpx.AsyncClient(timeout=10)
        self.sem = asyncio.Semaphore(16)

    async def on_ball(self, msg: dict) -> None:
        if self.vapid is None:
            return
        found = alert_for(msg)
        if not found:
            return
        pref, payload = found
        t = asyncio.create_task(self.fanout(pref, payload), name="push-alert")
        self.tasks.add(t)
        t.add_done_callback(self.tasks.discard)

    async def fanout(self, pref: str, payload: dict) -> dict:
        async with self.sessionmaker() as db:
            rows = (
                await db.execute(
                    select(PushSubscription, User.prefs).join(
                        User, User.id == PushSubscription.user_id
                    )
                )
            ).all()
        subs = [s for s, prefs in rows if (prefs or {}).get(pref, PREF_DEFAULTS[pref])]
        return await self.deliver(subs, payload)

    async def deliver(self, subs: list[PushSubscription], payload: dict) -> dict:
        if self.vapid is None or not subs:
            return {"sent": 0, "failed": 0, "removed": 0}
        data = json.dumps(payload, separators=(",", ":")).encode()
        results = await asyncio.gather(*(self._one(s, data) for s in subs))
        ok = [s.id for s, r in zip(subs, results, strict=True) if r == "ok"]
        gone = [s.id for s, r in zip(subs, results, strict=True) if r == "gone"]
        bad = [s.id for s, r in zip(subs, results, strict=True) if r == "error"]
        async with self.sessionmaker() as db:
            if ok:
                await db.execute(
                    update(PushSubscription)
                    .where(PushSubscription.id.in_(ok))
                    .values(last_success_at=datetime.now(UTC), failures=0)
                )
            if bad:
                await db.execute(
                    update(PushSubscription)
                    .where(PushSubscription.id.in_(bad))
                    .values(failures=PushSubscription.failures + 1)
                )
            await db.execute(
                delete(PushSubscription).where(
                    PushSubscription.id.in_(gone) | (PushSubscription.failures >= MAX_FAILURES)
                )
            )
            await db.commit()
        return {"sent": len(ok), "failed": len(bad), "removed": len(gone)}

    async def _one(self, s: PushSubscription, data: bytes) -> str:
        async with self.sem:
            try:
                code = await webpush.send(
                    self.client, self.vapid, s.endpoint, s.p256dh, s.auth, data
                )
            except Exception as e:  # network error or invalid keys: count as a failure
                log.warning("push send failed: %s", type(e).__name__)
                return "error"
        if code in (200, 201, 202):
            return "ok"
        if code in (404, 410):
            return "gone"
        log.warning("push service answered %s", code)
        return "error"

    async def close(self) -> None:
        for t in list(self.tasks):
            t.cancel()
        await self.client.aclose()
