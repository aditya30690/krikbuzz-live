"""POST /api/matches/:id/chat (rate-limited, moderated) and GET .../chat (history)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.deps import DB, CurrentUser
from app.models import ChatMessage, MatchState, User
from app.realtime.hub import dumps
from app.services.moderation import ai_verdict, local_verdict

router = APIRouter(prefix="/api/matches", tags=["chat"])

CHAT_LIMIT, CHAT_WINDOW = 5, 10.0  # five messages per ten seconds, per fan


class ChatIn(BaseModel):
    text: str = Field(max_length=1000)

    @field_validator("text")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())  # single line, no control characters
        if not 1 <= len(v) <= 280:
            raise ValueError("message must be 1-280 characters")
        return v


def message_json(m: ChatMessage, user_name: str) -> dict:
    return {
        "type": "chat",
        "id": m.id,
        "matchId": m.match_id,
        "user": {"id": str(m.user_id), "name": user_name},
        "text": m.text,
        "createdAt": m.created_at.isoformat(),
    }


async def _match_exists(db, match_id: str) -> None:
    if await db.scalar(select(MatchState.match_id).where(MatchState.match_id == match_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Match not found")


@router.post("/{match_id}/chat", status_code=status.HTTP_201_CREATED)
async def post_chat(match_id: str, body: ChatIn, request: Request, user: CurrentUser, db: DB):
    await _match_exists(db, match_id)
    # Every attempt counts (blocked ones too), so the limit also stops moderation probing.
    wait = await request.app.state.limiter.hit(f"chat:{user.id}", CHAT_LIMIT, CHAT_WINDOW)
    if wait is not None:
        return JSONResponse(
            {
                "detail": "Too many messages: limit is 5 per 10 seconds",
                "retryAfter": round(wait, 2),
            },
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            headers={"Retry-After": str(max(1, round(wait + 0.49)))},
        )
    # Layer 1 (deterministic) first; the AI layer only sees what layer 1 lets through.
    reason = local_verdict(body.text) or await ai_verdict(
        body.text, getattr(request.app.state, "llm", None)
    )
    if reason:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Message blocked by moderation: {reason}"
        )
    msg = ChatMessage(match_id=match_id, user_id=user.id, text=body.text)
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    out = message_json(msg, user.name)
    await request.app.state.bus.publish(dumps(out))
    return {"message": out}


@router.get("/{match_id}/chat")
async def chat_history(
    match_id: str,
    db: DB,
    before: Annotated[int | None, Query(ge=1)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> dict:
    """Most recent messages (or those older than `before`), returned oldest first."""
    await _match_exists(db, match_id)
    q = (
        select(ChatMessage, User.name)
        .join(User, User.id == ChatMessage.user_id)
        .where(ChatMessage.match_id == match_id)
    )
    if before is not None:
        q = q.where(ChatMessage.id < before)
    rows = (await db.execute(q.order_by(ChatMessage.id.desc()).limit(limit))).all()
    return {"messages": [message_json(m, name) for m, name in reversed(rows)]}
