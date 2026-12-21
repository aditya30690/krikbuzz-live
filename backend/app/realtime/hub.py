"""Per-instance fan-out of live events to WebSocket clients.

Guarantees for ball messages delivered to each client: strictly increasing seq, no gaps,
no duplicates. How:
- The hub keeps the last seq it dispatched per match. A duplicate (seq <= last) is dropped.
  A jump (seq > last + 1, e.g. a lost Redis message or out-of-order publishes) is refilled
  from Postgres before the new ball is dispatched.
- A watchdog notices a stalled stream (no ball for interval + 0.75 s while fans are watching)
  and catches up from Postgres, covering a lost *last* message or a Redis outage.
- Messages are serialised once and the same string is queued to every client (cheap fan-out).
- Each client has a bounded queue; a client that falls that far behind is disconnected and
  will reconnect with `since`, replaying from Postgres. Nothing is ever silently skipped.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cricket.views import ball_json, balls_with_commentary
from app.models import Ball

log = logging.getLogger("krikbuzz.hub")

Item = tuple[int | None, str]  # (seq for ball messages else None, JSON text)


def dumps(obj: dict) -> str:
    return json.dumps(obj, separators=(",", ":"))


@dataclass(eq=False)
class Client:
    queue_max: int
    queue: asyncio.Queue[Item] = field(init=False)
    overflow: bool = False

    def __post_init__(self) -> None:
        self.queue = asyncio.Queue(maxsize=self.queue_max)

    def offer(self, item: Item) -> None:
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            self.overflow = True


class Hub:
    def __init__(
        self, maker: async_sessionmaker[AsyncSession], queue_max: int, stall_after: float
    ) -> None:
        self.maker = maker
        self.queue_max = queue_max
        self.stall_after = stall_after
        self.clients: dict[str, set[Client]] = {}
        self.last_seq: dict[str, int] = {}
        self.last_at: dict[str, float] = {}
        self.last_viewer_at = time.monotonic()
        self._locks: dict[str, asyncio.Lock] = {}
        self._watchdog: asyncio.Task | None = None

    # ------------------------------------------------------------------ clients
    def register(self, match_id: str) -> Client:
        c = Client(self.queue_max)
        self.clients.setdefault(match_id, set()).add(c)
        self.last_viewer_at = time.monotonic()
        return c

    def unregister(self, match_id: str, c: Client) -> None:
        self.clients.get(match_id, set()).discard(c)
        self.last_viewer_at = time.monotonic()

    def viewer_count(self) -> int:
        return sum(len(s) for s in self.clients.values())

    def idle_for(self) -> float:
        return 0.0 if self.viewer_count() else time.monotonic() - self.last_viewer_at

    # ------------------------------------------------------------------ inbound
    async def handle(self, body: str) -> None:
        """Entry point for every bus message (already signature-verified)."""
        try:
            data = json.loads(body)
            match_id = data["matchId"]
        except (ValueError, KeyError, TypeError):
            log.warning("dropped malformed bus message")
            return
        if data.get("type") != "ball":
            self._broadcast(match_id, (None, body))
            return
        async with self._lock(match_id):
            await self._ingest(match_id, int(data["seq"]), body)

    async def _ingest(self, match_id: str, seq: int, body: str) -> None:
        last = self.last_seq.get(match_id)
        if last is not None and seq <= last:
            return  # duplicate (e.g. after a refill)
        if last is not None and seq > last + 1 and self.clients.get(match_id):
            await self._refill(match_id, last, seq)
        self._dispatch(match_id, seq, body)

    def _dispatch(self, match_id: str, seq: int, body: str) -> None:
        self.last_seq[match_id] = seq
        self.last_at[match_id] = time.monotonic()
        self._broadcast(match_id, (seq, body))

    def _broadcast(self, match_id: str, item: Item) -> None:
        for c in self.clients.get(match_id, ()):
            c.offer(item)

    # ------------------------------------------------------------------ database recovery
    async def _refill(self, match_id: str, after: int, before: int | None) -> None:
        q = balls_with_commentary(match_id).where(Ball.seq > after)
        if before is not None:
            q = q.where(Ball.seq < before)
        async with self.maker() as db:
            rows = (await db.execute(q.order_by(Ball.seq).limit(2000))).all()
        for r, c in rows:
            self._dispatch(match_id, r.seq, dumps(ball_json(match_id, r, commentary=c)))

    async def catch_up(self, match_id: str) -> None:
        async with self._lock(match_id):
            last = self.last_seq.get(match_id)
            if last is None:
                return  # no baseline yet: the next live ball becomes it
            await self._refill(match_id, last, None)
            self.last_at[match_id] = time.monotonic()

    async def catch_up_all(self) -> None:
        for match_id in [m for m, cs in self.clients.items() if cs]:
            try:
                await self.catch_up(match_id)
            except Exception:
                log.exception("catch-up failed for %s", match_id)

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(0.5)
            now = time.monotonic()
            for match_id, cs in list(self.clients.items()):
                if cs and now - self.last_at.get(match_id, now) > self.stall_after:
                    try:
                        await self.catch_up(match_id)
                    except Exception:
                        log.exception("watchdog catch-up failed")

    def start(self) -> None:
        self._watchdog = asyncio.create_task(self._watch(), name="hub-watchdog")

    async def stop(self) -> None:
        if self._watchdog:
            self._watchdog.cancel()

    def _lock(self, match_id: str) -> asyncio.Lock:
        return self._locks.setdefault(match_id, asyncio.Lock())
