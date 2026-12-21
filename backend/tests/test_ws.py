"""WebSocket replay/live tests against a real uvicorn server (in-process bus) + bus/hub units."""

import asyncio
import json
import socket
import time

import pytest
import uvicorn
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app.realtime.bus import _Signer
from app.realtime.hub import Client

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="session")
async def ws_url(app):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, lifespan="off", log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)
    yield f"ws://127.0.0.1:{port}/ws"
    server.should_exit = True
    await task


def sim(app):
    return app.state.simulators["demo"]  # its listener publishes to the bus, like production


async def next_msg(c, timeout=5.0) -> dict:
    return json.loads(await asyncio.wait_for(c.recv(), timeout))


async def next_ball(c, timeout=5.0) -> dict:
    """Next ball message, skipping other live types (leaderboard, chat, summary)."""
    while (m := await next_msg(c, timeout))["type"] != "ball":
        pass
    return m


async def until_live(c) -> list[dict]:
    """Collect replayed balls until the 'live' marker."""
    hello = await next_msg(c)
    assert hello["type"] == "hello"
    balls = []
    while True:
        m = await next_msg(c)
        if m["type"] == "live":
            return balls
        assert m["type"] == "ball"
        balls.append(m)


async def test_replay_then_live_in_order_within_one_second(app, ws_url):
    start = (await sim(app).bowl())["seq"]
    for _ in range(5):
        await sim(app).bowl()
    async with connect(f"{ws_url}?matchId=demo&since={start}") as c:
        replay = await until_live(c)
        assert [b["seq"] for b in replay] == list(range(start + 1, start + 6))
        for _ in range(3):
            bowled = await sim(app).bowl()
            got = await next_ball(c)
            assert got["seq"] == bowled["seq"]
            assert time.time() * 1000 - got["ts"] <= 1000


async def test_without_since_starts_live(app, ws_url):
    async with connect(f"{ws_url}?matchId=demo") as c:
        assert await until_live(c) == []
        bowled = await sim(app).bowl()
        assert (await next_ball(c))["seq"] == bowled["seq"]


async def test_handoff_race_many_clients_no_gaps_no_duplicates(app, ws_url):
    """Clients connect with an old `since` WHILE balls are being bowled continuously."""
    start = (await sim(app).bowl())["seq"]
    for _ in range(10):
        await sim(app).bowl()
    stop = asyncio.Event()

    async def bowler():
        while not stop.is_set():
            await sim(app).bowl()
            await asyncio.sleep(0.02)

    async def fan(delay: float) -> list[int]:
        await asyncio.sleep(delay)
        seqs = []
        async with connect(f"{ws_url}?matchId=demo&since={start}") as c:
            while True:
                try:
                    m = await next_msg(c, timeout=3.0)
                except TimeoutError:
                    return seqs
                if m["type"] == "ball":
                    seqs.append(m["seq"])

    task = asyncio.create_task(bowler())
    fans = [asyncio.create_task(fan(i * 0.05)) for i in range(12)]
    await asyncio.sleep(2.0)
    stop.set()
    await task
    results = await asyncio.gather(*fans)
    final = (await sim(app).bowl())["seq"] - 1  # last ball bowled by the background task
    for seqs in results:
        assert seqs[: final - start] == list(range(start + 1, final + 1)), "gap or duplicate"
        assert len(seqs) == len(set(seqs))


async def test_lost_bus_message_is_refilled_from_database(app, ws_url):
    s = sim(app)
    async with connect(f"{ws_url}?matchId=demo") as c:
        await until_live(c)
        listeners, s.listeners = s.listeners, []
        lost = await s.bowl()  # committed but never published (lost Redis event)
        s.listeners = listeners
        nxt = await s.bowl()
        assert (await next_ball(c))["seq"] == lost["seq"]
        assert (await next_ball(c))["seq"] == nxt["seq"]


async def test_lost_last_message_recovered_by_watchdog(app, ws_url):
    s = sim(app)
    async with connect(f"{ws_url}?matchId=demo") as c:
        await until_live(c)
        await s.bowl()
        await next_ball(c)  # gives the hub a baseline
        listeners, s.listeners = s.listeners, []
        lost = await s.bowl()
        s.listeners = listeners
        got = await next_ball(c, timeout=app.state.hub.stall_after + 2)
        assert got["seq"] == lost["seq"]


@pytest.mark.parametrize(
    "query,code",
    [("matchId=demo&since=abc", 4400), ("matchId=demo&since=-1", 4400), ("matchId=nope", 4404)],
)
async def test_bad_parameters_close_with_code(ws_url, query, code):
    async with connect(f"{ws_url}?{query}") as c:
        with pytest.raises(ConnectionClosed) as err:
            while True:
                await asyncio.wait_for(c.recv(), 5)
        assert err.value.rcvd.code == code


async def test_balls_api_returns_everything_missed(app, client):
    """Contract: GET /balls?since returns all missed deliveries (paged via hasMore)."""
    start = (await sim(app).bowl())["seq"]
    for _ in range(7):
        await sim(app).bowl()
    got, since = [], start
    while True:
        r = (
            await client.get("/api/matches/demo/balls", params={"since": since, "limit": 3})
        ).json()
        got += [b["seq"] for b in r["balls"]]
        if not r["hasMore"]:
            break
        since = r["balls"][-1]["seq"]
    assert got == list(range(start + 1, start + 8))


# ---------------------------------------------------------------- units
def test_bus_signature_rejects_tampering():
    s = _Signer("k" * 40)
    raw = s.sign('{"type":"ball","seq":5}')
    assert s.verify(raw) == '{"type":"ball","seq":5}'
    assert s.verify(raw.replace('"seq":5', '"seq":6')) is None
    assert s.verify("no-signature") is None
    assert _Signer("other" * 10).verify(raw) is None


def test_slow_client_flagged_not_blocking():
    c = Client(queue_max=2)
    for i in range(3):
        c.offer((i, "x"))
    assert c.overflow and c.queue.qsize() == 2


async def test_hub_drops_duplicates_and_orders_out_of_order(app):
    from app.realtime.hub import dumps

    hub = app.state.hub
    c = hub.register("demo")
    try:
        a = await sim(app).bowl()  # published normally -> hub baseline
        # Out of order: newer ball arrives first; hub refills the older one from Postgres.
        listeners, sim(app).listeners = sim(app).listeners, []
        b = await sim(app).bowl()
        d = await sim(app).bowl()
        sim(app).listeners = listeners
        await hub.handle(dumps(d))
        await hub.handle(dumps(b))  # late duplicate: dropped
        seqs = []
        while not c.queue.empty():
            seq, _ = c.queue.get_nowait()
            if seq is not None:
                seqs.append(seq)
        assert seqs[-3:] == [a["seq"], b["seq"], d["seq"]]
    finally:
        hub.unregister("demo", c)
