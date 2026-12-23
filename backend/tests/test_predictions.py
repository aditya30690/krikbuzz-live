"""Predictions: window rule, one per fan per over, settlement 10/3/0, void, leaderboard."""

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.cricket.engine import new_game
from app.models import Prediction
from app.services.predictions import bucket_for, points_for, target_game

pytestmark = pytest.mark.anyio
PW = "fan-password-123"


# ---------------------------------------------------------------- pure rules
@pytest.mark.parametrize(
    "runs,bucket", [(0, "0-5"), (5, "0-5"), (6, "6-10"), (10, "6-10"), (11, "11+"), (36, "11+")]
)
def test_bucket_boundaries(runs, bucket):
    assert bucket_for(runs) == bucket


@pytest.mark.parametrize(
    "bucket,runs,points",
    [
        ("0-5", 3, 10),
        ("6-10", 3, 3),
        ("11+", 3, 0),
        ("0-5", 8, 3),
        ("6-10", 8, 10),
        ("11+", 8, 3),
        ("0-5", 14, 0),
        ("6-10", 14, 3),
        ("11+", 14, 10),
    ],
)
def test_points_table(bucket, runs, points):
    assert points_for(bucket, runs) == points


def test_window_rule():
    st = new_game(4, 0)
    assert target_game(st, 1, 0) == 4  # over 0 not started yet
    st.bowler, st.legal = 6, 0  # first delivery of over 0 bowled (even a wide)
    assert target_game(st, 1, 0) is None and target_game(st, 1, 1) == 4
    st.bowler, st.legal = None, 6  # over 0 complete, over 1 not started
    assert target_game(st, 1, 0) is None and target_game(st, 1, 1) == 4
    assert target_game(st, 2, 0) == 4  # future innings
    st.innings = 2
    assert target_game(st, 1, 19) is None  # past innings
    st.finished = True
    assert target_game(st, 1, 0) == 5  # next game


# ---------------------------------------------------------------- helpers
async def fan(client) -> dict:
    email = f"p_{uuid.uuid4().hex[:10]}@example.test"
    r = await client.post("/api/auth/signup", json={"email": email, "password": PW})
    return {"Authorization": f"Bearer {r.json()['token']}", "_id": r.json()["user"]["id"]}


def hdr(f: dict) -> dict:
    return {"Authorization": f["Authorization"]}


async def at_over_start(app, client) -> tuple[int, int]:
    """Bowl until an over boundary; return the (innings, over) about to start."""
    sim = app.state.simulators["demo"]
    while True:
        m = (await client.get("/api/matches/demo")).json()["match"]
        if m["status"] == "live" and m["score"]["legalBalls"] % 6 == 0:
            st = await sim_state(app)
            if st.bowler is None and st.legal < 114:  # leave room for later overs
                return st.innings, st.legal // 6
        await sim.bowl()


async def sim_state(app):
    from app.cricket.engine import GameState
    from app.models import MatchState

    async with app.state.sessionmaker() as db:
        row = await db.get(MatchState, "demo")
        return GameState.from_json(row.state)


async def predict(client, f, innings, over, bucket):
    return await client.post(
        "/api/matches/demo/predictions",
        headers=hdr(f),
        json={"innings": innings, "over": over, "bucket": bucket},
    )


# ---------------------------------------------------------------- API
async def test_settlement_exact_adjacent_miss_and_leaderboard(app, client):
    a, b, c = await fan(client), await fan(client), await fan(client)
    inn, over = await at_over_start(app, client)
    for f, bucket in ((a, "0-5"), (b, "6-10"), (c, "11+")):
        r = await predict(client, f, inn, over, bucket)
        assert r.status_code == 201, r.text
        p = r.json()["prediction"]
        assert (p["innings"], p["over"], p["bucket"], p["status"]) == (inn, over, bucket, "pending")

    hub = app.state.hub
    watcher = hub.register("demo")
    try:
        sim = app.state.simulators["demo"]
        for _ in range(6):  # six dots: 0 runs -> bucket 0-5
            last = await sim.bowl(forced="dot")
        assert last["overSummary"]["runs"] == 0 and last["overSummary"]["bucket"] == "0-5"
        assert last["overSummary"]["settled"] == 3
        # The leaderboard push runs off the delivery hot path: allow it a few seconds.
        kinds: list[str] = []
        for _ in range(50):
            while not watcher.queue.empty():
                kinds.append(watcher.queue.get_nowait()[1])
            if any('"type":"leaderboard"' in k for k in kinds):
                break
            await asyncio.sleep(0.1)
        assert any('"type":"leaderboard"' in k for k in kinds), "leaderboard not pushed live"
    finally:
        hub.unregister("demo", watcher)

    for f, pts in ((a, 10), (b, 3), (c, 0)):
        mine = (await client.get("/api/matches/demo/predictions", headers=hdr(f))).json()
        assert mine["predictions"][0]["points"] == pts
        assert mine["predictions"][0]["status"] == "settled"

    board = (await client.get("/api/matches/demo/leaderboard")).json()
    assert set(board) == {"leaderboard", "players"}
    rows = {r["userId"]: r for r in board["leaderboard"]}
    assert rows[a["_id"]]["points"] == 10 and rows[a["_id"]]["exact"] == 1
    assert rows[b["_id"]]["points"] == 3 and rows[c["_id"]]["points"] == 0
    assert rows[a["_id"]]["rank"] < rows[b["_id"]]["rank"] < rows[c["_id"]]["rank"]
    pts = [r["points"] for r in board["leaderboard"]]
    assert pts == sorted(pts, reverse=True)
    assert set(board["leaderboard"][0]) == {"rank", "userId", "name", "points", "settled", "exact"}


async def test_closed_once_over_starts(app, client):
    f = await fan(client)
    inn, over = await at_over_start(app, client)
    await app.state.simulators["demo"].bowl()  # first ball of the over
    r = await predict(client, f, inn, over, "6-10")
    assert r.status_code == 409 and "closed" in r.json()["detail"]
    assert (await predict(client, f, inn, over + 1, "6-10")).status_code == 201


async def test_one_prediction_per_fan_per_over_even_concurrently(app, client):
    f = await fan(client)
    inn, over = await at_over_start(app, client)
    rs = await asyncio.gather(*(predict(client, f, inn, over + 1, "0-5") for _ in range(5)))
    assert sorted(r.status_code for r in rs) == [201, 409, 409, 409, 409]


async def test_predictions_racing_the_first_ball_are_always_settled(app, client):
    """Predictions fired at the same moment as the over's first ball: each is either rejected
    (409) or accepted AND later settled. Nothing accepted can be left pending."""
    fans = [await fan(client) for _ in range(6)]
    inn, over = await at_over_start(app, client)
    sim = app.state.simulators["demo"]
    results = await asyncio.gather(
        sim.bowl(forced="single"), *(predict(client, f, inn, over, "0-5") for f in fans)
    )
    codes = [r.status_code for r in results[1:]]
    assert set(codes) <= {201, 409}
    for _ in range(12):
        m = await sim.bowl(forced="dot")
        if m["marker"]:
            break
    async with app.state.sessionmaker() as db:
        rows = (
            await db.scalars(
                select(Prediction).where(
                    Prediction.innings == inn,
                    Prediction.over == over,
                    Prediction.user_id.in_([uuid.UUID(f["_id"]) for f in fans]),
                )
            )
        ).all()
    assert len(rows) == codes.count(201)
    assert all(p.status == "settled" and p.points == 10 for p in rows)


async def test_unplayed_overs_are_voided(app, client):
    f = await fan(client)
    inn, over = await at_over_start(app, client)
    assert (await predict(client, f, inn, 19, "11+")).status_code == 201
    sim = app.state.simulators["demo"]
    for _ in range(12):
        m = await sim.bowl(forced="wicket")
        if m["marker"] in ("innings_end", "match_end"):
            break
    mine = (await client.get("/api/matches/demo/predictions", headers=hdr(f))).json()
    assert mine["predictions"][0]["status"] == "void" and mine["predictions"][0]["points"] is None


@pytest.mark.parametrize(
    "body",
    [
        {"innings": 1, "over": 0, "bucket": "5-6"},
        {"innings": 1, "over": 20, "bucket": "0-5"},
        {"innings": 3, "over": 0, "bucket": "0-5"},
        {"innings": 1, "over": -1, "bucket": "0-5"},
        {"innings": 1, "bucket": "0-5"},
    ],
)
async def test_prediction_validation(client, body):
    f = await fan(client)
    r = await client.post("/api/matches/demo/predictions", headers=hdr(f), json=body)
    assert r.status_code == 422


async def test_prediction_auth_and_unknown_match(client):
    body = {"innings": 1, "over": 0, "bucket": "0-5"}
    assert (await client.post("/api/matches/demo/predictions", json=body)).status_code == 401
    f = await fan(client)
    r = await client.post("/api/matches/nope/predictions", headers=hdr(f), json=body)
    assert r.status_code == 404
    assert (await client.get("/api/matches/nope/leaderboard")).status_code == 404
