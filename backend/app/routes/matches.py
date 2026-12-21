"""GET /api/matches, GET /api/matches/:id, GET /api/matches/:id/balls, POST .../simulate."""

from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.cricket.engine import FORCEABLE, GameState
from app.cricket.simulator import Simulator
from app.cricket.views import ball_json, balls_with_commentary, state_json
from app.deps import DB, AdminUser
from app.models import Ball, Match, MatchState

router = APIRouter(prefix="/api/matches", tags=["matches"])

MAX_PAGE = 1000


async def _load(db, match_id: str) -> tuple[Match, MatchState]:
    row = (
        await db.execute(
            select(Match, MatchState)
            .join(MatchState, MatchState.match_id == Match.id)
            .where(Match.id == match_id)
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Match not found")
    return row


def _match_json(m: Match, s: MatchState) -> dict:
    return {
        "id": m.id,
        "title": m.title,
        "lastSeq": s.last_seq,
        **state_json(GameState.from_json(s.state)),
    }


@router.get("")
async def list_matches(db: DB) -> dict:
    rows = await db.execute(
        select(Match, MatchState)
        .join(MatchState, MatchState.match_id == Match.id)
        .order_by(Match.id)
    )
    return {"matches": [_match_json(m, s) for m, s in rows]}


@router.get("/{match_id}")
async def get_match(match_id: str, db: DB) -> dict:
    return {"match": _match_json(*await _load(db, match_id))}


@router.get("/{match_id}/balls")
async def list_balls(
    match_id: str,
    db: DB,
    since: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE)] = MAX_PAGE,
) -> dict:
    """Balls with seq > since, ascending. Without `since`, the most recent `limit` balls.
    Pages are capped at 1000; `hasMore` tells the client to ask again from the last seq."""
    _, state = await _load(db, match_id)
    q = balls_with_commentary(match_id)
    if since is not None:
        rows = (await db.execute(q.where(Ball.seq > since).order_by(Ball.seq).limit(limit))).all()
    else:
        rows = list(reversed((await db.execute(q.order_by(Ball.seq.desc()).limit(limit))).all()))
    last = rows[-1][0].seq if rows else (since or 0)
    return {
        "balls": [ball_json(match_id, b, commentary=c) for b, c in rows],
        "lastSeq": state.last_seq,
        "hasMore": last < state.last_seq,
    }


class SimulateIn(BaseModel):
    event: Literal[FORCEABLE] | None = None  # type: ignore[valid-type]
    count: int = Field(default=1, ge=1, le=30)


@router.post("/{match_id}/simulate")
async def simulate(
    match_id: str,
    request: Request,
    db: DB,
    _admin: AdminUser,
    body: Annotated[SimulateIn | None, Body()] = None,
) -> dict:
    """Admin only: bowl deliveries immediately (optionally forcing the outcome, e.g. a wicket
    to demo notifications). Uses the same locked transaction as the live simulator, so it is
    safe alongside it and keeps seq strictly increasing."""
    await _load(db, match_id)
    body = body or SimulateIn()
    sims: dict = request.app.state.simulators
    sim = sims.get(match_id) or Simulator(request.app.state.sessionmaker, match_id)
    balls = [await sim.bowl(forced=body.event) for _ in range(body.count)]
    return {"balls": balls}
