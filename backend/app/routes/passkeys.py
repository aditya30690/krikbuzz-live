"""WebAuthn passkeys: register (signed in), discoverable login, list and remove.

Every ceremony is verified server-side by py_webauthn (origin, RP ID hash, challenge,
signature, user presence, sign counter). Challenges are random, stored in Postgres so any
instance can finish a ceremony, expire after 5 minutes, and are consumed exactly once.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import AuthChallenge, Passkey, User
from app.routes.auth import _auth_response

log = logging.getLogger("krikbuzz.passkeys")
router = APIRouter(prefix="/api/auth/passkeys", tags=["passkeys"])
CHALLENGE_TTL = timedelta(minutes=5)
_FAILED = "Passkey verification failed"


def _origins() -> list[str]:
    return [o.strip().rstrip("/") for o in get_settings().webauthn_origins.split(",") if o.strip()]


def passkey_json(p: Passkey) -> dict:
    return {
        "id": p.id,
        "name": p.name,
        "createdAt": p.created_at.isoformat() if p.created_at else None,
        "lastUsedAt": p.last_used_at.isoformat() if p.last_used_at else None,
    }


async def _new_challenge(db, kind: str, challenge: bytes, user_id=None) -> str:
    await db.execute(delete(AuthChallenge).where(AuthChallenge.expires_at < func.now()))
    row = AuthChallenge(
        kind=kind,
        challenge=challenge,
        user_id=user_id,
        expires_at=datetime.now(UTC) + CHALLENGE_TTL,
    )
    db.add(row)
    await db.commit()
    return str(row.id)


async def _consume(db, challenge_id: str, kind: str, user_id=None) -> bytes:
    """Atomically take a live challenge (single use)."""
    try:
        q = delete(AuthChallenge).where(
            AuthChallenge.id == challenge_id,
            AuthChallenge.kind == kind,
            AuthChallenge.expires_at > func.now(),
        )
        if user_id is not None:
            q = q.where(AuthChallenge.user_id == user_id)
        challenge = await db.scalar(q.returning(AuthChallenge.challenge))
    except Exception:  # malformed UUID etc.
        await db.rollback()
        challenge = None
    if challenge is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Passkey request expired; try again")
    return challenge


async def _limit(request: Request, key: str, n: int, window: int) -> None:
    if (await request.app.state.limiter.hit(key, n, window)) is not None:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many attempts; try later")


# ---------------------------------------------------------------- registration
@router.post("/register/options")
async def register_options(request: Request, user: CurrentUser, db: DB) -> dict:
    await _limit(request, f"pk-reg:{user.id}", 10, 300)
    s = get_settings()
    existing = (await db.scalars(select(Passkey).where(Passkey.user_id == user.id))).all()
    opts = generate_registration_options(
        rp_id=s.webauthn_rp_id,
        rp_name=s.webauthn_rp_name,
        user_id=user.id.bytes,
        user_name=user.email,
        user_display_name=user.name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,  # discoverable: login without email
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=p.credential_id) for p in existing],
    )
    cid = await _new_challenge(db, "register", opts.challenge, user.id)
    return {"challengeId": cid, "options": json.loads(options_to_json(opts))}


class RegisterIn(BaseModel):
    challengeId: str = Field(max_length=64)  # noqa: N815
    credential: dict
    name: str | None = Field(default=None, max_length=60)


@router.post("/register/verify", status_code=status.HTTP_201_CREATED)
async def register_verify(body: RegisterIn, user: CurrentUser, db: DB) -> dict:
    s = get_settings()
    challenge = await _consume(db, body.challengeId, "register", user.id)
    try:
        v = verify_registration_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=s.webauthn_rp_id,
            expected_origin=_origins(),
        )
    except Exception as exc:
        await db.commit()  # the challenge stays consumed
        log.info("passkey registration rejected: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _FAILED) from None
    transports = body.credential.get("response", {}).get("transports") or []
    key = Passkey(
        user_id=user.id,
        credential_id=v.credential_id,
        public_key=v.credential_public_key,
        sign_count=v.sign_count,
        transports=[t for t in transports if isinstance(t, str)][:8],
        name=(body.name or "").strip()[:60] or "Passkey",
    )
    db.add(key)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This passkey is already registered"
        ) from None
    await db.refresh(key)
    return {"passkey": passkey_json(key)}


@router.get("")
async def list_passkeys(user: CurrentUser, db: DB) -> dict:
    rows = (
        await db.scalars(
            select(Passkey).where(Passkey.user_id == user.id).order_by(Passkey.created_at)
        )
    ).all()
    return {"passkeys": [passkey_json(p) for p in rows]}


@router.delete("/{passkey_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_passkey(passkey_id: int, user: CurrentUser, db: DB) -> Response:
    gone = await db.scalar(
        delete(Passkey)
        .where(Passkey.id == passkey_id, Passkey.user_id == user.id)
        .returning(Passkey.id)
    )
    await db.commit()
    if gone is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Passkey not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- authentication
@router.post("/login/options")
async def login_options(request: Request, db: DB) -> dict:
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")
    await _limit(request, f"pk-login:{ip}", 20, 300)
    opts = generate_authentication_options(
        rp_id=get_settings().webauthn_rp_id,
        user_verification=UserVerificationRequirement.PREFERRED,
    )
    cid = await _new_challenge(db, "login", opts.challenge)
    return {"challengeId": cid, "options": json.loads(options_to_json(opts))}


class LoginIn(BaseModel):
    challengeId: str = Field(max_length=64)  # noqa: N815
    credential: dict


@router.post("/login/verify")
async def login_verify(body: LoginIn, db: DB) -> dict:
    s = get_settings()
    challenge = await _consume(db, body.challengeId, "login")
    await db.commit()  # consumed even if what follows fails
    try:
        raw_id = base64url_to_bytes(str(body.credential.get("rawId") or body.credential.get("id")))
    except Exception:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _FAILED) from None
    key = await db.scalar(select(Passkey).where(Passkey.credential_id == raw_id).with_for_update())
    if key is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _FAILED)
    handle = (body.credential.get("response") or {}).get("userHandle")
    user = await db.get(User, key.user_id)
    try:
        if handle and base64url_to_bytes(handle) != user.id.bytes:
            raise ValueError("user handle mismatch")
        v = verify_authentication_response(
            credential=body.credential,
            expected_challenge=challenge,
            expected_rp_id=s.webauthn_rp_id,
            expected_origin=_origins(),
            credential_public_key=key.public_key,
            credential_current_sign_count=key.sign_count,
        )
    except Exception as exc:
        await db.rollback()
        log.info("passkey login rejected: %s", type(exc).__name__)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _FAILED) from None
    key.sign_count = v.new_sign_count
    key.last_used_at = datetime.now(UTC)
    await db.commit()
    return _auth_response(user)
