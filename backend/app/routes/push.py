"""Web Push subscriptions for live alerts. A fan signs in, the browser subscribes with our
VAPID public key, and the subscription is stored here; `PushAlerts` sends to it."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from app.config import get_settings
from app.deps import DB, CurrentUser
from app.models import PushSubscription
from app.services import webpush
from app.services.alerts import vapid_from

router = APIRouter(prefix="/api/push", tags=["push"])
MAX_PER_USER = 10
_OFF = "Push notifications are not configured on this server"


def _require_vapid():
    v = vapid_from(get_settings())
    if v is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, _OFF)
    return v


class Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=120)
    auth: str = Field(min_length=16, max_length=40)

    @field_validator("p256dh")
    @classmethod
    def _point(cls, v: str) -> str:
        try:
            raw = webpush.unb64u(v)
        except ValueError as e:
            raise ValueError("p256dh must be base64url") from e
        if len(raw) != 65 or raw[0] != 4:
            raise ValueError("p256dh must be an uncompressed P-256 public key")
        return v

    @field_validator("auth")
    @classmethod
    def _auth(cls, v: str) -> str:
        try:
            ok = len(webpush.unb64u(v)) == 16
        except ValueError:
            ok = False
        if not ok:
            raise ValueError("auth must be 16 bytes, base64url")
        return v


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: Keys

    @field_validator("endpoint")
    @classmethod
    def _endpoint(cls, v: str) -> str:
        if not webpush.allowed_endpoint(v):
            raise ValueError("endpoint must be an https URL of a browser push service")
        return v


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=1000)


@router.get("/key")
async def public_key() -> dict:
    return {"publicKey": _require_vapid().public_key}


@router.post("/subscriptions", status_code=status.HTTP_201_CREATED)
async def subscribe(body: SubscriptionIn, user: CurrentUser, db: DB) -> dict:
    _require_vapid()
    sub = await db.scalar(
        select(PushSubscription).where(PushSubscription.endpoint == body.endpoint)
    )
    if sub is None:
        count = await db.scalar(select(func.count()).where(PushSubscription.user_id == user.id))
        if count >= MAX_PER_USER:
            raise HTTPException(status.HTTP_409_CONFLICT, "Too many devices; remove one first")
        sub = PushSubscription(user_id=user.id, endpoint=body.endpoint, p256dh="", auth="")
        db.add(sub)
    # The same browser re-subscribing (or a new account on a shared device) takes it over.
    sub.user_id, sub.p256dh, sub.auth, sub.failures = user.id, body.keys.p256dh, body.keys.auth, 0
    await db.commit()
    return {"subscription": {"id": sub.id}}


@router.post("/unsubscribe", status_code=status.HTTP_204_NO_CONTENT)
async def unsubscribe(body: EndpointIn, user: CurrentUser, db: DB) -> Response:
    sub = await db.scalar(
        select(PushSubscription).where(
            PushSubscription.endpoint == body.endpoint, PushSubscription.user_id == user.id
        )
    )
    if sub is not None:
        await db.delete(sub)
        await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/subscriptions")
async def my_devices(user: CurrentUser, db: DB) -> dict:
    n = await db.scalar(select(func.count()).where(PushSubscription.user_id == user.id))
    return {"devices": n}


@router.post("/test")
async def test_alert(request: Request, user: CurrentUser, db: DB) -> dict:
    """Send a test notification to the caller's own devices (3 per minute)."""
    _require_vapid()
    if (await request.app.state.limiter.hit(f"push-test:{user.id}", 3, 60)) is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many test alerts; wait a minute"
        )
    subs = list(
        (
            await db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id))
        ).all()
    )
    if not subs:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No device is subscribed for this account")
    alerts = request.app.state.alerts
    return await alerts.deliver(
        subs,
        {
            "title": "Krikbuzz alerts are on",
            "body": "You'll get a notification the moment a wicket falls.",
            "url": "/arena",
            "tag": "kb-test",
        },
    )
