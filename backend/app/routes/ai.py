"""Ask the Match and innings summaries."""

from __future__ import annotations

import logging
import re
from collections import OrderedDict

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.ai import ask as ask_mod
from app.ai.facts import load_facts
from app.ai.summary import summarise
from app.deps import DB
from app.models import InningsSummary, MatchState

log = logging.getLogger("krikbuzz.ai")
router = APIRouter(prefix="/api/matches", tags=["ai"])

ASK_LIMIT, ASK_WINDOW = 10, 60  # per client
_answers: OrderedDict[tuple, str] = OrderedDict()  # (match, last_seq, question) -> answer


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("question must not be blank")
        return v


def _client_key(request: Request) -> str:
    # Behind Caddy the real client is the last X-Forwarded-For hop it appended.
    fwd = request.headers.get("x-forwarded-for")
    host = fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")
    return f"ask:{host}"


@router.post("/{match_id}/ask")
async def ask(match_id: str, body: AskIn, request: Request, db: DB):
    """Contract: {"question"} -> {"answer"}. Answers only from this match's stored data."""
    if await db.get(MatchState, match_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Match not found")
    wait = await request.app.state.limiter.hit(_client_key(request), ASK_LIMIT, ASK_WINDOW)
    if wait is not None:
        secs = max(1, round(wait + 0.49))
        return JSONResponse(
            {"detail": "Too many questions, slow down", "retryAfter": secs},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(secs)},
        )
    facts = await load_facts(db, match_id)
    norm = re.sub(r"[^a-z0-9 ]", "", body.question.lower())
    key = (match_id, facts.state.game_no, facts.items[-1][1], norm)  # last fact = data version
    if key in _answers:
        return {"answer": _answers[key]}
    answer, source = await ask_mod.answer(body.question, facts, request.app.state.llm)
    log.info("ask answered via %s", source)
    if source != "refusal" or answer in (ask_mod.REFUSAL, ask_mod.UNVERIFIED):
        _answers[key] = answer
        if len(_answers) > 1024:
            _answers.popitem(last=False)
    return {"answer": answer}


def summary_json(s: InningsSummary) -> dict:
    return {
        "type": "summary",
        "matchId": s.match_id,
        "game": s.game_no,
        "innings": s.innings,
        "headline": s.headline,
        "highlights": s.highlights,
        "source": s.source,
        "createdAt": s.created_at.isoformat() if s.created_at else None,
    }


@router.get("/{match_id}/summaries")
async def summaries(match_id: str, db: DB) -> dict:
    """Innings summaries, newest first (each has exactly three highlights)."""
    if await db.get(MatchState, match_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Match not found")
    rows = (
        await db.scalars(
            select(InningsSummary)
            .where(InningsSummary.match_id == match_id)
            .order_by(InningsSummary.game_no.desc(), InningsSummary.innings.desc())
            .limit(10)
        )
    ).all()
    return {"summaries": [summary_json(s) for s in rows]}


async def ensure_summaries(maker, llm, match_id: str, game_no: int) -> list[dict]:
    """Create summaries for every completed innings of a game that lacks one. Idempotent
    (primary key + ON CONFLICT DO NOTHING), so racing instances cannot duplicate them."""
    async with maker() as db:
        facts = await load_facts(db, match_id, game_no)
        have = set(
            (
                await db.scalars(
                    select(InningsSummary.innings).where(
                        InningsSummary.match_id == match_id, InningsSummary.game_no == game_no
                    )
                )
            ).all()
        )
    created = []
    for no, inn in sorted(facts.innings.items()):
        if not inn.complete or no in have:
            continue
        s = await summarise(inn, llm)
        async with maker() as db:
            row = (
                await db.execute(
                    insert(InningsSummary)
                    .values(
                        match_id=match_id,
                        game_no=game_no,
                        innings=no,
                        headline=s["headline"],
                        highlights=s["highlights"],
                        source=s["source"],
                        model=s["model"],
                    )
                    .on_conflict_do_nothing()
                    .returning(InningsSummary)
                )
            ).scalar_one_or_none()
            await db.commit()
        if row is not None:
            created.append(summary_json(row))
    return created
