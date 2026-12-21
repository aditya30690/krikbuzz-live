"""Simulator + match API integration tests against a real PostgreSQL."""

import asyncio

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError

from app.config import Settings
from app.cricket.simulator import Simulator
from app.models import Ball, Game, MatchState

pytestmark = pytest.mark.anyio
ADMIN = {"email": "admin@krikbuzz.test", "password": "admin-test-password-123"}


def sim_for(app) -> Simulator:
    return Simulator(app.state.sessionmaker, "demo", interval=2.5, instance_id="test")


async def last_seq(app) -> int:
    async with app.state.sessionmaker() as db:
        return await db.scalar(select(MatchState.last_seq).where(MatchState.match_id == "demo"))


async def token(client, creds) -> dict:
    r = await client.post("/api/auth/login", json=creds)
    return {"Authorization": f"Bearer {r.json()['token']}"}


def assert_consistent(balls: list[dict]) -> None:
    """Seq contiguous and each score = previous score + runs (within an innings)."""
    for prev, cur in zip(balls, balls[1:], strict=False):
        assert cur["seq"] == prev["seq"] + 1
        if (cur["game"], cur["innings"]) == (prev["game"], prev["innings"]):
            assert cur["score"]["runs"] == prev["score"]["runs"] + cur["runs"]
            assert cur["score"]["legalBalls"] == prev["score"]["legalBalls"] + cur["legal"]


# ---------------------------------------------------------------- persistence & seq
async def test_balls_persist_with_increasing_seq(app):
    start = await last_seq(app)
    balls = [await sim_for(app).bowl() for _ in range(8)]
    assert [b["seq"] for b in balls] == list(range(start + 1, start + 9))
    assert all(b["type"] == "ball" for b in balls)
    assert_consistent(balls)
    async with app.state.sessionmaker() as db:
        n = await db.scalar(select(func.count()).where(Ball.match_id == "demo", Ball.seq > start))
    assert n == 8 and await last_seq(app) == start + 8


async def test_restart_resumes_seq_and_state(app):
    before = await sim_for(app).bowl()
    restarted = sim_for(app)  # a brand-new instance, as after a server restart
    await restarted.ensure_match()  # must not reset anything
    after = await restarted.bowl()
    assert after["seq"] == before["seq"] + 1
    assert_consistent([before, after])


async def test_concurrent_bowlers_never_duplicate_or_skip(app):
    a, b = sim_for(app), sim_for(app)
    start = await last_seq(app)
    balls = await asyncio.gather(*[(a if i % 2 else b).bowl() for i in range(12)])
    seqs = sorted(x["seq"] for x in balls)
    assert seqs == list(range(start + 1, start + 13))
    assert_consistent(sorted(balls, key=lambda x: x["seq"]))


async def test_match_loops_with_seq_continuing(app):
    sim = sim_for(app)
    async with app.state.sessionmaker() as db:
        game0 = await db.scalar(select(MatchState.game_no).where(MatchState.match_id == "demo"))
    last = None
    for _ in range(45):  # forced wickets end both innings quickly
        last = await sim.bowl(forced="wicket")
        if last["marker"] == "match_end":
            break
    assert last["marker"] == "match_end" and last["result"]
    nxt = await sim.bowl()
    assert nxt["game"] == game0 + 1 and nxt["seq"] == last["seq"] + 1
    assert nxt["innings"] == 1 and nxt["score"]["legalBalls"] <= 1
    async with app.state.sessionmaker() as db:
        g = await db.get(Game, ("demo", game0))
        g2 = await db.get(Game, ("demo", game0 + 1))
    assert g.result == last["result"] and g.ended_at is not None
    assert g2.batting_first == 1 - g.batting_first


# ---------------------------------------------------------------- leadership lease
async def test_lease_single_leader_fencing_and_failover(app):
    a, b = sim_for(app), sim_for(app)
    async with app.state.sessionmaker() as db:
        await db.execute(update(MatchState).values(leader=None, lease_until=None))
        await db.commit()
    assert await a.try_acquire()
    assert not await b.try_acquire()
    assert await a.bowl(as_leader=True) is not None
    assert await b.bowl(as_leader=True) is None  # not the leader: refuses to bowl
    # Leader stalls: its lease expires, B takes over, and A is fenced out.
    async with app.state.sessionmaker() as db:
        await db.execute(update(MatchState).values(lease_until=text("now() - interval '1 second'")))
        await db.commit()
    assert await b.try_acquire()
    assert await a.bowl(as_leader=True) is None and not a.is_leader
    assert await b.bowl(as_leader=True) is not None
    await b.release()  # clean shutdown hands over immediately
    assert await a.try_acquire()
    await a.release()


async def test_live_cadence_at_most_three_seconds(app):
    """Run the real leader loop at the configured interval and measure delivery gaps."""
    assert Settings().ball_interval_seconds <= 3.0
    with pytest.raises(ValidationError):
        Settings(ball_interval_seconds=3.5)
    sim = sim_for(app)
    stamps: list[float] = []
    loop = asyncio.get_running_loop()

    async def record(_msg):
        stamps.append(loop.time())

    sim.listeners.append(record)
    async with app.state.sessionmaker() as db:
        await db.execute(update(MatchState).values(leader=None, lease_until=None))
        await db.commit()
    sim.start()
    await asyncio.sleep(8.4)
    await sim.stop()
    gaps = [b - a for a, b in zip(stamps, stamps[1:], strict=False)]
    assert len(stamps) >= 3, stamps
    assert max(gaps) <= 3.0, gaps


# ---------------------------------------------------------------- REST contract
async def test_list_matches_contract(client):
    r = await client.get("/api/matches")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"matches"}
    demo = next(m for m in body["matches"] if m["id"] == "demo")
    assert isinstance(demo["lastSeq"], int) and demo["status"] in ("live", "finished")
    assert {"runs", "wickets", "overs", "runRate"} <= set(demo["score"])


async def test_balls_since_contract(app, client):
    sim = sim_for(app)
    first = await sim.bowl()
    for _ in range(4):
        await sim.bowl()
    r = await client.get("/api/matches/demo/balls", params={"since": first["seq"]})
    assert r.status_code == 200
    balls = r.json()["balls"]
    assert [b["seq"] for b in balls] == list(range(first["seq"] + 1, first["seq"] + 5))
    assert all(b["type"] == "ball" and isinstance(b["seq"], int) for b in balls)
    assert_consistent(balls)
    tail = await client.get("/api/matches/demo/balls", params={"since": balls[-1]["seq"]})
    assert tail.json()["balls"] == [] and tail.json()["hasMore"] is False
    recent = (await client.get("/api/matches/demo/balls", params={"limit": 3})).json()["balls"]
    assert [b["seq"] for b in recent] == [b["seq"] for b in balls[-3:]]


async def test_balls_paging_has_more(client):
    r = (await client.get("/api/matches/demo/balls", params={"since": 0, "limit": 2})).json()
    assert len(r["balls"]) == 2 and r["hasMore"] is True


@pytest.mark.parametrize(
    "path,params,code",
    [
        ("/api/matches/nope/balls", {}, 404),
        ("/api/matches/nope", {}, 404),
        ("/api/matches/demo/balls", {"since": -1}, 422),
        ("/api/matches/demo/balls", {"since": "abc"}, 422),
        ("/api/matches/demo/balls", {"limit": 5000}, 422),
    ],
)
async def test_balls_errors(client, path, params, code):
    assert (await client.get(path, params=params)).status_code == code


# ---------------------------------------------------------------- admin simulate
async def test_simulate_requires_admin(client, unique_email):
    assert (await client.post("/api/matches/demo/simulate")).status_code == 401
    await client.post(
        "/api/auth/signup", json={"email": unique_email, "password": "fan-password-123"}
    )
    fan = await token(client, {"email": unique_email, "password": "fan-password-123"})
    assert (await client.post("/api/matches/demo/simulate", headers=fan)).status_code == 403


async def test_simulate_forced_events(client):
    adm = await token(client, ADMIN)
    r = await client.post("/api/matches/demo/simulate", headers=adm, json={"event": "six"})
    assert r.status_code == 200
    (ball,) = r.json()["balls"]
    assert ball["runsBat"] == 6 and ball["event"] == "SIX"
    r = await client.post("/api/matches/demo/simulate", headers=adm, json={"count": 3})
    seqs = [b["seq"] for b in r.json()["balls"]]
    assert seqs == [ball["seq"] + 1, ball["seq"] + 2, ball["seq"] + 3]
    r = await client.post("/api/matches/demo/simulate", headers=adm)  # empty body allowed
    assert r.status_code == 200 and len(r.json()["balls"]) == 1
    bad = await client.post("/api/matches/demo/simulate", headers=adm, json={"event": "eight"})
    assert bad.status_code == 422
    assert (await client.post("/api/matches/nope/simulate", headers=adm)).status_code == 404


# ---------------------------------------------------------------- database integrity
_VALID_BALL = (
    "INSERT INTO balls (match_id, seq, game_no, innings, batting_team, over, ball, legal,"
    " batter, non_striker, bowler, runs_bat, extra_type, extra_runs, boundary, wicket_kind,"
    " player_out, free_hit, score_runs, score_wkts, score_legal)"
    " SELECT 'demo', :seq, max(game_no), 1, 0, 0, 1, true, 0, 1, 6, 0, NULL, 0, false, NULL,"
    " NULL, false, 0, 0, 1 FROM games"
)


async def test_duplicate_seq_rejected_by_primary_key(app):
    async with app.state.sessionmaker() as db:
        seq = await db.scalar(select(func.max(Ball.seq)))
        with pytest.raises(IntegrityError):
            await db.execute(text(_VALID_BALL).bindparams(seq=seq))
        await db.rollback()


@pytest.mark.parametrize(
    "bad",
    [
        "legal = true, extra_type = 'wide', extra_runs = 1",  # a wide is never legal
        "runs_bat = 5",  # impossible runs off the bat
        "free_hit = true, wicket_kind = 'bowled', player_out = 0",  # bowled on a free hit
        "wicket_kind = 'caught'",  # wicket without a dismissed player
        "over = 20",  # zero-based overs stop at 19
    ],
)
async def test_ball_check_constraints(app, bad):
    async with app.state.sessionmaker() as db:
        seq = await db.scalar(select(func.max(Ball.seq))) + 10_000
        await db.execute(text(_VALID_BALL).bindparams(seq=seq))  # valid row is accepted
        with pytest.raises(IntegrityError):
            await db.execute(
                text(f"UPDATE balls SET {bad} WHERE match_id = 'demo' AND seq = :seq").bindparams(
                    seq=seq
                )
            )
        await db.rollback()  # nothing is left behind


async def test_idle_pause_stops_all_bowling(app):
    """Dev-only idle pause: no deliveries (and no DB calls) while nobody is watching."""
    sim = sim_for(app)
    sim.should_pause = lambda: True
    before = await last_seq(app)
    sim.start()
    await asyncio.sleep(3.5)
    await sim.stop()
    assert await last_seq(app) == before and not sim.is_leader
