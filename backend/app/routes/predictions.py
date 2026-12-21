"""POST /api/matches/:id/predictions, GET .../predictions (mine), GET .../leaderboard."""

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.cricket.engine import GameState
from app.deps import DB, CurrentUser
from app.models import MatchState, Prediction
from app.services.predictions import leaderboard, prediction_json, target_game

router = APIRouter(prefix="/api/matches", tags=["predictions"])


class PredictionIn(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=0, le=19, description="zero-based over index (ball 12.3 is over 12)")
    bucket: Literal["0-5", "6-10", "11+"]


@router.post("/{match_id}/predictions", status_code=status.HTTP_201_CREATED)
async def place_prediction(match_id: str, body: PredictionIn, user: CurrentUser, db: DB) -> dict:
    # Same transaction as the user lookup. FOR SHARE waits for an in-flight delivery
    # (FOR UPDATE), so the window check can never race with the first ball of the over.
    row = await db.scalar(
        select(MatchState).where(MatchState.match_id == match_id).with_for_update(read=True)
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Match not found")
    game = target_game(GameState.from_json(row.state), body.innings, body.over)
    if game is None:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Predictions for this over are closed")
    pred = Prediction(
        user_id=user.id,
        match_id=match_id,
        game_no=game,
        innings=body.innings,
        over=body.over,
        bucket=body.bucket,
    )
    db.add(pred)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail="You already predicted this over"
        ) from None
    await db.refresh(pred)
    return {"prediction": prediction_json(pred)}


@router.get("/{match_id}/predictions")
async def my_predictions(match_id: str, user: CurrentUser, db: DB) -> dict:
    rows = await db.scalars(
        select(Prediction)
        .where(Prediction.match_id == match_id, Prediction.user_id == user.id)
        .order_by(Prediction.id.desc())
        .limit(50)
    )
    return {"predictions": [prediction_json(p) for p in rows]}


@router.get("/{match_id}/leaderboard")
async def get_leaderboard(match_id: str, db: DB) -> dict:
    if await db.scalar(select(MatchState.match_id).where(MatchState.match_id == match_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Match not found")
    return await leaderboard(db, match_id)
