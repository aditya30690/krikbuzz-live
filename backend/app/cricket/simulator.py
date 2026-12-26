"""Always-live match simulator.

Correctness model
- Every delivery is one transaction that locks the match_state row (SELECT ... FOR UPDATE),
  reads the engine state, appends the ball with seq = last_seq + 1, and saves the new state.
  Sequence numbers therefore survive restarts and match loops, and can never repeat
  (also enforced by the balls primary key).
- Leadership is a lease stored in that same row (leader, lease_until), using the database
  clock. Only the lease holder bowls on schedule; every tick re-checks the lease inside the
  locked transaction (fencing), so a paused or partitioned old leader cannot bowl.
  A crashed leader is replaced within LEASE_SECONDS; a clean shutdown hands over immediately.
- Ticks follow a fixed-rate schedule (start + k * interval), so database latency does not
  accumulate into slower deliveries.
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.commentary import template
from app.cricket.engine import GameState, new_game, play_delivery
from app.cricket.views import ball_json
from app.models import Ball, Commentary, Game, MatchState
from app.services.predictions import settle_over

log = logging.getLogger("krikbuzz.simulator")

LEASE_SECONDS = 5  # 2 x ball interval: survives one slow tick, bounds crash failover to ~6 s
Listener = Callable[[dict], Awaitable[None]]


STANDBY_POLL = 0.25  # seconds between standby lease attempts


def _lease_expr():
    return func.now() + text(f"interval '{LEASE_SECONDS} seconds'")


class Simulator:
    def __init__(
        self,
        maker: async_sessionmaker[AsyncSession],
        match_id: str = "demo",
        interval: float = 2.5,
        instance_id: str = "api",
    ) -> None:
        self.maker = maker
        self.match_id = match_id
        self.interval = interval
        self.db_seconds = 0.0
        self.me = f"{instance_id}:{uuid.uuid4().hex[:8]}"
        self.listeners: list[Listener] = []
        self.is_leader = False
        self._task: asyncio.Task | None = None
        # Listeners (bus publish, leaderboard push, alerts) run on one ordered worker so a slow
        # Redis/DB call after the commit never delays the next delivery.
        self._outbox: asyncio.Queue[tuple[dict, asyncio.Future | None]] | None = None
        self._outbox_task: asyncio.Task | None = None
        # Development only: when this returns True the loop makes no DB calls at all,
        # letting serverless Postgres suspend while nobody is watching.
        self.should_pause: Callable[[], bool] | None = None
        self.annotate: Callable[[dict], tuple[str, str, str | None]] | None = None
        self.snapshot: tuple[dict, int] | None = None

    # ------------------------------------------------------------------ setup
    async def ensure_match(self) -> None:
        """Create game 1 and the state row once; safe if several instances race."""
        async with self.maker() as db, db.begin():
            await db.execute(
                insert(Game)
                .values(match_id=self.match_id, game_no=1, batting_first=0)
                .on_conflict_do_nothing()
            )
            await db.execute(
                insert(MatchState)
                .values(
                    match_id=self.match_id,
                    last_seq=0,
                    game_no=1,
                    state=new_game(1, 0).to_json(),
                )
                .on_conflict_do_nothing()
            )

    # ------------------------------------------------------------------ leadership
    async def try_acquire(self) -> bool:
        async with self.maker() as db, db.begin():
            got = await db.scalar(
                update(MatchState)
                .where(
                    MatchState.match_id == self.match_id,
                    (MatchState.leader.is_(None))
                    | (MatchState.leader == self.me)
                    | (MatchState.lease_until < text("now()")),
                )
                .values(leader=self.me, lease_until=_lease_expr())
                .returning(MatchState.match_id)
            )
        self.is_leader = got is not None
        return self.is_leader

    async def release(self) -> None:
        async with self.maker() as db, db.begin():
            await db.execute(
                update(MatchState)
                .where(MatchState.match_id == self.match_id, MatchState.leader == self.me)
                .values(leader=None, lease_until=None)
            )
        self.is_leader = False

    # ------------------------------------------------------------------ one delivery
    async def bowl(
        self, forced: str | None = None, as_leader: bool = False, wait_listeners: bool = True
    ) -> dict | None:
        """Bowl one delivery atomically. With as_leader=True the lease is verified and renewed
        in the same transaction; returns None if this instance is no longer the leader."""
        t_db = time.perf_counter()
        async with self.maker() as db:
            async with db.begin():
                res = (
                    await db.execute(
                        select(MatchState, (MatchState.lease_until > func.now()).label("valid"))
                        .where(MatchState.match_id == self.match_id)
                        .with_for_update(of=MatchState)
                    )
                ).one_or_none()
                if res is None:
                    raise LookupError(f"match {self.match_id} not initialised")
                row, lease_valid = res
                if as_leader:
                    # Fencing: verified under the row lock, using the database clock.
                    if row.leader != self.me or not lease_valid:
                        self.is_leader = False
                        return None
                    row.lease_until = _lease_expr()

                st = GameState.from_json(row.state)
                if st.finished:
                    nxt = st.game_no + 1
                    st = new_game(nxt, 1 - st.batting_first)
                    db.add(
                        Game(match_id=self.match_id, game_no=nxt, batting_first=st.batting_first)
                    )
                    await db.flush()

                seq = row.last_seq + 1
                # Seeded per seq: reproducible, and independent of which instance bowls it.
                rng = random.Random(f"{self.match_id}:{seq}")  # noqa: S311 (simulation, not crypto)
                rec = play_delivery(st, rng, forced)
                result = rec.pop("result")
                ball = Ball(match_id=self.match_id, seq=seq, **rec)
                db.add(ball)
                settled = None
                if rec["marker"] is not None:  # over (or innings) complete: settle atomically
                    await db.flush()
                    settled = await settle_over(
                        db,
                        self.match_id,
                        rec["game_no"],
                        rec["innings"],
                        rec["over"],
                        innings_over=rec["marker"] != "over_end",
                    )
                if result is not None:
                    await db.execute(
                        update(Game)
                        .where(Game.match_id == self.match_id, Game.game_no == st.game_no)
                        .values(result=result, ended_at=func.now())
                    )
                msg = ball_json(self.match_id, ball)
                if result is not None:
                    msg["result"] = result
                # Commentary for EVERY ball, stored atomically with it. annotate() is an
                # in-memory lookup of pre-generated AI lines (or a labelled template):
                # it never waits on the network, so the live score is never delayed.
                text_, source, model = (
                    self.annotate(msg) if self.annotate else (template(msg), "template", None)
                )
                db.add(
                    Commentary(
                        match_id=self.match_id, seq=seq, text=text_, source=source, model=model
                    )
                )
                msg["commentary"] = {"text": text_, "source": source}
                row.last_seq = seq
                row.game_no = st.game_no
                state_json = st.to_json()
                row.state = state_json
                row.updated_at = func.now()
            self.db_seconds = time.perf_counter() - t_db
            msg["ts"] = int(time.time() * 1000)  # committed: the ball is now official
            self.snapshot = (state_json, seq)  # look-ahead input for the commentary planner
            if settled is not None:
                msg["overSummary"] = settled
        await self._dispatch(msg, wait_listeners)
        return msg

    async def _notify(self, msg: dict) -> None:
        for fn in self.listeners:
            try:
                await fn(msg)
            except Exception:  # listeners must never break the feed
                log.exception("ball listener failed")

    async def _dispatch(self, msg: dict, wait: bool) -> None:
        if self._outbox is None:  # no worker (tests, tools): run inline
            await self._notify(msg)
            return
        fut = asyncio.get_running_loop().create_future() if wait else None
        self._outbox.put_nowait((msg, fut))  # one queue: delivery order == seq order
        if fut is not None:
            await fut

    async def _deliver(self) -> None:
        assert self._outbox is not None
        while True:
            msg, fut = await self._outbox.get()
            try:
                await self._notify(msg)
            finally:
                if fut is not None and not fut.done():
                    fut.set_result(None)

    # ------------------------------------------------------------------ loop
    async def run(self) -> None:
        await self.ensure_match()
        loop = asyncio.get_running_loop()
        next_t = loop.time()
        lag = 0.0
        while True:
            if self.should_pause is not None and self.should_pause():
                await asyncio.sleep(1.0)
                next_t = loop.time()
                continue
            try:
                if not self.is_leader and not await self.try_acquire():
                    # Standby polls often (a cheap indexed UPDATE) so a clean hand-over on
                    # deploy stays inside the 3 s delivery budget; a crash: within the lease.
                    await asyncio.sleep(STANDBY_POLL)
                    next_t = loop.time()
                    continue
                t0 = loop.time()
                bowled = await self.bowl(as_leader=True, wait_listeners=False)
                took = loop.time() - t0
                if took > self.interval * 0.6 or lag > 0.25:  # cadence early warning
                    log.warning(
                        "slow tick: %.2f s (db %.2f s, loop lag %.2f s, interval %.1f s)",
                        took,
                        self.db_seconds,
                        lag,
                        self.interval,
                    )
                if bowled is None:
                    log.warning("lost simulator lease; standing by")
                    continue
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("simulator tick failed; retrying")
                await asyncio.sleep(1.0)
                next_t = loop.time()
                continue
            next_t += self.interval
            now = loop.time()
            if next_t < now - self.interval:  # far behind (e.g. DB stall): resync, no burst
                next_t = now
            await asyncio.sleep(max(0.0, next_t - now))
            lag = max(0.0, loop.time() - next_t)  # how late the loop woke us (event-loop stalls)

    def start(self) -> None:
        self._outbox = asyncio.Queue()
        self._outbox_task = asyncio.create_task(self._deliver(), name=f"outbox:{self.match_id}")
        self._task = asyncio.create_task(self.run(), name=f"simulator:{self.match_id}")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            except Exception:
                log.exception("simulator task ended with an error")
        if self._outbox_task:
            self._outbox_task.cancel()
            q, self._outbox, self._outbox_task = self._outbox, None, None
            while q is not None and not q.empty():  # never leave a waiting caller hanging
                _, fut = q.get_nowait()
                if fut is not None and not fut.done():
                    fut.set_result(None)
        if self.is_leader:
            try:
                await self.release()  # immediate hand-over on deploy/restart
            except Exception:
                log.exception("lease release failed")
