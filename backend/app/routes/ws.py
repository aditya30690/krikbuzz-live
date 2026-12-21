"""WebSocket /ws?matchId=<id>&since=<seq>

Race-free replay-to-live handoff:
1. Register with the hub FIRST, so every live ball published from now on is buffered.
2. Replay balls with seq > since from Postgres, in pages, in order.
3. Switch to live: drain the buffer, dropping seq <= last sent; if a buffered ball jumps
   ahead, refill the gap from Postgres first. If the buffer overflowed during a long replay,
   keep replaying from Postgres (which has everything) until caught up.
Result: every ball exactly once, in seq order, with no gaps, across reconnects.

Without `since` the client starts live from the current ball (use GET /balls for history).
Messages: {"type":"hello"} first, balls as {"type":"ball","seq":...}, then other live events.
Close codes: 4400 bad query, 4404 unknown match, 1013 client too slow (reconnect with since).
"""

import asyncio
import contextlib
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.cricket.views import ball_json, balls_with_commentary
from app.models import Ball, MatchState
from app.realtime.hub import Client, dumps

router = APIRouter()
log = logging.getLogger("krikbuzz.ws")
PAGE = 500


async def _balls_after(maker, match_id: str, after: int, before: int | None = None) -> list:
    q = balls_with_commentary(match_id).where(Ball.seq > after)
    if before is not None:
        q = q.where(Ball.seq < before)
    async with maker() as db:
        return list((await db.execute(q.order_by(Ball.seq).limit(PAGE))).all())


async def _send_rows(ws: WebSocket, match_id: str, rows: list) -> int:
    for r, c in rows:
        await ws.send_text(dumps(ball_json(match_id, r, commentary=c)))
    return rows[-1][0].seq


@router.websocket("/ws")
async def live(ws: WebSocket) -> None:
    await ws.accept()
    app = ws.app
    maker, hub = app.state.sessionmaker, getattr(app.state, "hub", None)
    if maker is None or hub is None:
        await ws.close(code=1011, reason="live feed unavailable")
        return

    match_id = ws.query_params.get("matchId") or ""
    since_raw = ws.query_params.get("since")
    since: int | None = None
    if since_raw is not None:
        if not since_raw.isdigit() or len(since_raw) > 18:
            await ws.close(code=4400, reason="since must be a non-negative integer")
            return
        since = int(since_raw)

    client = hub.register(match_id)  # step 1: buffer live events before reading the DB
    try:
        async with maker() as db:
            last_seq = await db.scalar(
                select(MatchState.last_seq).where(MatchState.match_id == match_id)
            )
        if last_seq is None:
            await ws.close(code=4404, reason="match not found")
            return
        await ws.send_text(dumps({"type": "hello", "matchId": match_id, "lastSeq": last_seq}))
        last_sent = last_seq if since is None else since

        # step 2: replay from Postgres until fully caught up
        while True:
            rows = await _balls_after(maker, match_id, last_sent)
            if rows:
                last_sent = await _send_rows(ws, match_id, rows)
            if len(rows) < PAGE:
                if not client.overflow:
                    break
                _reset(client)  # buffer lost during a long replay: Postgres has it all
        await ws.send_text(dumps({"type": "live", "matchId": match_id, "lastSeq": last_sent}))

        # step 3: live
        await _pump(ws, maker, match_id, client, last_sent)
    except WebSocketDisconnect:
        pass
    except Exception:
        log.exception("websocket error")
        with contextlib.suppress(Exception):
            await ws.close(code=1011)
    finally:
        hub.unregister(match_id, client)


def _reset(client: Client) -> None:
    client.overflow = False
    while not client.queue.empty():
        client.queue.get_nowait()


async def _pump(ws: WebSocket, maker, match_id: str, client: Client, last_sent: int) -> None:
    receiver = asyncio.create_task(_drain_incoming(ws))
    try:
        while True:
            getter = asyncio.create_task(client.queue.get())
            done, _ = await asyncio.wait({getter, receiver}, return_when=asyncio.FIRST_COMPLETED)
            if receiver in done:
                getter.cancel()
                return  # client went away
            seq, body = getter.result()
            if client.overflow:
                await ws.close(code=1013, reason="too slow; reconnect with since")
                return
            if seq is not None:
                if seq <= last_sent:
                    continue
                while seq > last_sent + 1:  # gap: refill from Postgres, in order
                    rows = await _balls_after(maker, match_id, last_sent, seq)
                    if not rows:
                        break
                    last_sent = await _send_rows(ws, match_id, rows)
                last_sent = seq
            await ws.send_text(body)
    finally:
        receiver.cancel()


async def _drain_incoming(ws: WebSocket) -> None:
    """Fans don't send anything we act on; reading detects disconnects promptly."""
    with contextlib.suppress(WebSocketDisconnect):
        while True:
            await ws.receive_text()
