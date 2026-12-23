"""Account management: profile edits, password change, forgot/reset password, profile stats.

Security notes
- Reset tokens are 256-bit random, stored only as SHA-256 hashes, single use, 30 minutes.
- Forgot-password answers identically whether or not the email exists (no enumeration).
- Changing or resetting a password bumps users.token_version: every older JWT stops working.
"""

from __future__ import annotations

import hashlib
import html
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text, update

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import ChatMessage, Passkey, PasswordReset, Prediction, User
from app.routes.auth import _auth_response
from app.schemas import UserOut, _normalise_email
from app.security import hash_password, verify_password
from app.services import mailer
from app.services.predictions import prediction_json

log = logging.getLogger("krikbuzz.account")
router = APIRouter(prefix="/api/auth", tags=["account"])

RESET_TTL = timedelta(minutes=30)
PREF_KEYS = {
    "celebrations",
    "celebrationsFull",
    "wicketAlerts",
    "boundaryAlerts",
    "matchAlerts",
    "sounds",
}
_AVATAR = re.compile(r"^data:image/(png|jpeg|webp);base64,[A-Za-z0-9+/=]+$")


def _user_json(u: User) -> dict:
    return {"user": UserOut.model_validate(u).model_dump(mode="json", by_alias=True)}


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    favoriteTeam: Literal["MON", "THR", ""] | None = None  # noqa: N815 (JSON contract)
    avatar: str | None = Field(default=None, max_length=120_000)
    prefs: dict[str, bool] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = " ".join(v.split())
        if not v:
            raise ValueError("name must not be blank")
        return v

    @field_validator("avatar")
    @classmethod
    def _avatar(cls, v: str | None) -> str | None:
        if v and not _AVATAR.match(v):
            raise ValueError("avatar must be a PNG, JPEG or WebP data URL")
        return v

    @field_validator("prefs")
    @classmethod
    def _prefs(cls, v: dict | None) -> dict | None:
        if v is not None and not set(v) <= PREF_KEYS:
            raise ValueError(f"unknown preference; allowed: {sorted(PREF_KEYS)}")
        return v


@router.patch("/me")
async def update_me(body: ProfileIn, user: CurrentUser, db: DB) -> dict:
    sent = body.model_fields_set
    if "name" in sent and body.name:
        user.name = body.name
    if "favoriteTeam" in sent:
        user.favorite_team = body.favoriteTeam or None
    if "avatar" in sent:
        user.avatar = body.avatar or None  # "" or null removes it
    if "prefs" in sent and body.prefs is not None:
        user.prefs = {**(user.prefs or {}), **body.prefs}
    await db.commit()
    await db.refresh(user)
    return _user_json(user)


class PasswordChangeIn(BaseModel):
    currentPassword: str = Field(min_length=1, max_length=128)  # noqa: N815
    newPassword: str = Field(min_length=8, max_length=128)  # noqa: N815


@router.post("/password")
async def change_password(body: PasswordChangeIn, request: Request, user: CurrentUser, db: DB):
    wait = await request.app.state.limiter.hit(f"pwchange:{user.id}", 5, 300)
    if wait is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts; try later")
    if not await verify_password(user.password_hash, body.currentPassword):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.password_hash = await hash_password(body.newPassword)
    user.token_version += 1  # sign out every other session
    await db.commit()
    await db.refresh(user)
    return _auth_response(user)


class ForgotIn(BaseModel):
    email: str

    _email = field_validator("email")(_normalise_email)


def _reset_email(name: str, link: str) -> tuple[str, str]:
    text_body = (
        f"Hi {name},\n\nUse this link to choose a new Krikbuzz Live password. It works once and "
        f"expires in 30 minutes:\n\n{link}\n\nIf you didn't ask for this, ignore this email; "
        "your password stays the same.\n"
    )
    n, href = html.escape(name), html.escape(link, quote=True)
    html_body = (
        '<div style="font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:24px">'
        '<h2 style="margin:0 0 12px;letter-spacing:-.01em">KRIKBUZZ LIVE</h2>'
        f"<p>Hi {n},</p><p>Use the button below to choose a new password. It works once and "
        "expires in 30 minutes.</p>"
        f'<p><a href="{href}" style="display:inline-block;background:#b3122e;color:#fff;'
        'padding:12px 20px;border-radius:999px;text-decoration:none;font-weight:700">'
        "Reset password</a></p>"
        '<p style="color:#777;font-size:13px">If you didn\'t ask for this, ignore this email.</p>'
        "</div>"
    )
    return text_body, html_body


async def _deliver(to: str, name: str, link: str) -> None:
    s = get_settings()
    text_body, html_body = _reset_email(name, link)
    try:
        await mailer.send(s, to, "Reset your Krikbuzz Live password", text_body, html_body)
    except Exception as exc:  # never leak delivery problems to the requester
        log.error("password reset email failed: %s", type(exc).__name__)


def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")


@router.post("/forgot", status_code=status.HTTP_202_ACCEPTED)
async def forgot_password(body: ForgotIn, request: Request, tasks: BackgroundTasks, db: DB):
    s = get_settings()
    if not mailer.configured(s):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Password reset email is not configured"
        )
    limiter = request.app.state.limiter
    if (await limiter.hit(f"forgot:{body.email}", 3, 900)) is not None or (
        await limiter.hit(f"forgot-ip:{_client(request)}", 10, 900)
    ) is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests; try later")
    user = await db.scalar(select(User).where(User.email == body.email))
    if user is not None:
        token = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        # Only the newest link works: older unused links are retired.
        await db.execute(
            update(PasswordReset)
            .where(PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None))
            .values(used_at=now)
        )
        db.add(
            PasswordReset(
                user_id=user.id,
                token_hash=hashlib.sha256(token.encode()).digest(),
                expires_at=now + RESET_TTL,
            )
        )
        await db.commit()
        link = f"{s.public_url.rstrip('/')}/reset?token={token}"
        tasks.add_task(_deliver, user.email, user.name, link)
    return {"status": "If that email has an account, a reset link is on its way."}


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=8, max_length=128)


@router.post("/reset")
async def reset_password(body: ResetIn, db: DB) -> dict:
    digest = hashlib.sha256(body.token.encode()).digest()
    row = await db.scalar(
        select(PasswordReset)
        .where(
            PasswordReset.token_hash == digest,
            PasswordReset.used_at.is_(None),
            PasswordReset.expires_at > func.now(),
        )
        .with_for_update()
    )
    if row is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or expired")
    user = await db.get(User, row.user_id, with_for_update=True)
    row.used_at = datetime.now(UTC)
    user.password_hash = await hash_password(body.password)
    user.token_version += 1  # every existing session is signed out
    await db.commit()
    await db.refresh(user)
    return _auth_response(user)


# ---------------------------------------------------------------- profile statistics
_RANK = text(
    """
    WITH t AS (
        SELECT user_id, SUM(points) AS pts FROM predictions
        WHERE match_id = :m AND status <> 'void' GROUP BY user_id
    )
    SELECT (SELECT COUNT(*) FROM t WHERE t.pts > me.pts) + 1 AS rank,
           (SELECT COUNT(*) FROM t) AS players
    FROM t me WHERE me.user_id = :u
    """
)


@router.get("/me/stats")
async def my_stats(user: CurrentUser, db: DB) -> dict:
    """Profile numbers, all computed from stored predictions, chat and passkeys."""
    preds = (
        await db.scalars(
            select(Prediction)
            .where(Prediction.user_id == user.id)
            .order_by(Prediction.created_at.desc())
            .limit(500)
        )
    ).all()
    settled = [p for p in preds if p.status == "settled"]
    exact = sum(p.points == 10 for p in settled)
    close = sum(p.points == 3 for p in settled)
    points = sum(p.points or 0 for p in settled)
    rank_row = (await db.execute(_RANK, {"m": "demo", "u": user.id})).first()
    chats = await db.scalar(select(func.count()).where(ChatMessage.user_id == user.id)) or 0
    keys = await db.scalar(select(func.count()).where(Passkey.user_id == user.id)) or 0
    cumulative, run = [], 0
    for p in sorted(settled, key=lambda p: p.settled_at or p.created_at):
        run += p.points or 0
        cumulative.append({"label": f"G{p.game_no} I{p.innings} O{p.over + 1}", "points": run})
    rank = rank_row.rank if rank_row else None

    def badge(key: str, title: str, desc: str, have: int, need: int) -> dict:
        return {
            "id": key,
            "title": title,
            "description": desc,
            "earned": have >= need,
            "progress": min(have, need),
            "target": need,
        }

    return {
        "predictions": len(preds),
        "settled": len(settled),
        "pending": sum(p.status == "pending" for p in preds),
        "exact": exact,
        "close": close,
        "missed": len(settled) - exact - close,
        "accuracy": round(exact * 100 / len(settled), 1) if settled else None,
        "points": points,
        "rank": rank,
        "players": rank_row.players if rank_row else None,
        "chatMessages": chats,
        "passkeys": keys,
        "pointsSeries": cumulative[-60:],
        "history": [prediction_json(p) for p in preds[:50]],
        "achievements": [
            badge("first-call", "First call", "Make your first prediction", len(preds), 1),
            badge("bullseye", "Bullseye", "Predict an over's runs exactly", exact, 1),
            badge("sharpshooter", "Sharpshooter", "5 exact predictions", exact, 5),
            badge("half-century", "Half-century", "Score 50 prediction points", points, 50),
            badge("centurion", "Centurion", "Score 100 prediction points", points, 100),
            badge(
                "top-ten",
                "Top ten",
                "Reach the top 10",
                1 if rank and rank <= 10 and points else 0,
                1,
            ),
            badge("voice", "Voice of the stands", "Send 10 chat messages", chats, 10),
            badge("passkey", "Locked down", "Add a passkey to your account", keys, 1),
        ],
    }
