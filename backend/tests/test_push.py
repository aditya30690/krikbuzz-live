"""Web Push: RFC 8291 encryption (official test vector + receiver-side decryption), VAPID
JWT, endpoint allow-list (SSRF), subscription routes, preference-aware wicket fan-out, and
clean-up of expired subscriptions. No real push service is contacted."""

import hashlib
import hmac
import json
import os
import uuid

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import func, select

from app.config import get_settings
from app.models import PushSubscription
from app.services import webpush
from app.services.alerts import PushAlerts, alert_for

pytestmark = pytest.mark.anyio
PW = "push-password-123"
FCM = "https://fcm.googleapis.com/fcm/send/"


# ---------------------------------------------------------------- browser side (receiver)
class Browser:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.auth = os.urandom(16)
        self.endpoint = FCM + uuid.uuid4().hex

    @property
    def p256dh(self):
        return webpush.b64u(
            self.key.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
        )

    def json(self):
        return {
            "endpoint": self.endpoint,
            "keys": {"p256dh": self.p256dh, "auth": webpush.b64u(self.auth)},
        }

    def decrypt(self, body: bytes) -> bytes:
        return decrypt(body, self.key, self.auth)


def _hkdf(salt, ikm, info, n):
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]


def decrypt(body: bytes, ua_key, auth: bytes) -> bytes:
    salt, rs, idlen = body[:16], int.from_bytes(body[16:20], "big"), body[20]
    as_pub = body[21 : 21 + idlen]
    assert rs == 4096 and idlen == 65
    ua_pub = ua_key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub)
    ikm = _hkdf(auth, ua_key.exchange(ec.ECDH(), peer), b"WebPush: info\x00" + ua_pub + as_pub, 32)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    plain = AESGCM(cek).decrypt(nonce, body[21 + idlen :], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


# ---------------------------------------------------------------- crypto
def test_rfc8291_test_vector():
    """RFC 8291 section 5: fixed keys and salt must give the published ciphertext."""
    u = webpush.unb64u
    as_priv = ec.derive_private_key(
        int.from_bytes(u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1()
    )
    body = webpush.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        salt=u("DGv6ra1nlYgDCS1FRnbzlw"),
        sender_key=as_priv,
    )
    assert webpush.b64u(body) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6Tlz"
        "AC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )


def test_encrypt_round_trip_and_fresh_keys():
    b = Browser()
    one = webpush.encrypt(b"hello wicket", b.p256dh, webpush.b64u(b.auth))
    two = webpush.encrypt(b"hello wicket", b.p256dh, webpush.b64u(b.auth))
    assert b.decrypt(one) == b.decrypt(two) == b"hello wicket"
    assert one != two  # new salt and sender key every message
    with pytest.raises(ValueError):
        webpush.encrypt(b"x" * 4000, b.p256dh, webpush.b64u(b.auth))
    with pytest.raises(ValueError):
        webpush.encrypt(b"x", b.p256dh, webpush.b64u(b"short"))


def test_vapid_header_is_valid_es256_jwt():
    pub, priv = webpush.generate_keys()
    v = webpush.Vapid(pub, priv, "mailto:ops@example.test")
    h = v.headers(FCM + "abc")["Authorization"]
    t, k = h.removeprefix("vapid t=").split(", k=")
    assert k == pub
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64u(pub))
    claims = jwt.decode(t, key, algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert claims["sub"] == "mailto:ops@example.test" and claims["exp"] > 0


def test_endpoint_allow_list():
    ok = [
        FCM + "x",
        "https://updates.push.services.mozilla.com/wpush/v2/x",
        "https://wns2-par02p.notify.windows.com/w/?token=x",
        "https://web.push.apple.com/x",
    ]
    bad = [
        "http://fcm.googleapis.com/x",
        "https://fcm.googleapis.com.evil.test/x",
        "https://evil.test/fcm.googleapis.com",
        "https://localhost/x",
        "https://169.254.169.254/latest",
        "https://fcm.googleapis.com:8443/x",
        "https://notify.windows.com.evil.test/x",
    ]
    assert all(webpush.allowed_endpoint(u) for u in ok)
    assert not any(webpush.allowed_endpoint(u) for u in bad)


def test_alert_mapping():
    base = {
        "type": "ball", "seq": 9, "matchId": "demo", "game": 2, "battingTeam": "MON",
        "score": {"runs": 87, "wickets": 2, "overs": "10.3"},
        "batter": {"name": "Arjun Rao"}, "bowler": {"name": "Siddharth Kaul"},
    }  # fmt: skip
    pref, p = alert_for(
        {
            **base,
            "event": "WICKET",
            "wicket": {"kind": "bowled", "playerOut": {"name": "Arjun Rao"}},
        }
    )
    assert pref == "wicketAlerts" and p["title"] == "WICKET! MON 87/2 (10.3 ov)"
    assert "Arjun Rao bowled" in p["body"] and p["tag"] == "kb-wicket-9"
    assert alert_for({**base, "event": "SIX"})[0] == "boundaryAlerts"
    assert alert_for({**base, "event": None}) is None
    assert (
        alert_for({**base, "event": None, "marker": "match_end", "result": "MON won"})[0]
        == "matchAlerts"
    )


# ---------------------------------------------------------------- routes + fan-out
async def new_user(client):
    email = f"push_{uuid.uuid4().hex[:10]}@example.test"
    r = await client.post(
        "/api/auth/signup", json={"email": email, "password": PW, "name": "Push Fan"}
    )
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def vapid(app, monkeypatch):
    pub, priv = webpush.generate_keys()
    s = get_settings()
    monkeypatch.setattr(s, "vapid_public_key", pub)
    monkeypatch.setattr(s, "vapid_private_key", priv)
    monkeypatch.setattr(s, "vapid_subject", "mailto:ops@example.test")
    return pub


def fake_push_service(browsers, status=201):
    """A push service that decrypts each message with the browser's private key."""
    got = []

    def handler(req: httpx.Request):
        b = browsers.get(str(req.url))
        if b is None:  # a subscription left by another test
            return httpx.Response(201)
        assert req.headers["Content-Encoding"] == "aes128gcm"
        assert req.headers["Authorization"].startswith("vapid t=")
        got.append({"_url": str(req.url), **json.loads(b.decrypt(req.content))})
        return httpx.Response(status(b) if callable(status) else status)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), got


async def test_push_routes_unconfigured(app, client):
    h = await new_user(client)
    assert (await client.get("/api/push/key")).status_code == 503
    r = await client.post("/api/push/subscriptions", json=Browser().json(), headers=h)
    assert r.status_code == 503


async def test_subscribe_validation_and_lifecycle(app, client, vapid):
    assert (await client.get("/api/push/key")).json() == {"publicKey": vapid}
    b = Browser()
    assert (await client.post("/api/push/subscriptions", json=b.json())).status_code == 401
    h = await new_user(client)
    for bad in (
        {**b.json(), "endpoint": "https://evil.test/hook"},  # SSRF attempt
        {**b.json(), "keys": {"p256dh": "A" * 87, "auth": webpush.b64u(b.auth)}},
        {**b.json(), "keys": {"p256dh": b.p256dh, "auth": "short"}},
    ):
        assert (
            await client.post("/api/push/subscriptions", json=bad, headers=h)
        ).status_code == 422
    assert (
        await client.post("/api/push/subscriptions", json=b.json(), headers=h)
    ).status_code == 201
    # Re-subscribing the same browser updates in place; a second account takes it over.
    assert (
        await client.post("/api/push/subscriptions", json=b.json(), headers=h)
    ).status_code == 201
    h2 = await new_user(client)
    assert (
        await client.post("/api/push/subscriptions", json=b.json(), headers=h2)
    ).status_code == 201
    assert (await client.get("/api/push/subscriptions", headers=h)).json() == {"devices": 0}
    assert (await client.get("/api/push/subscriptions", headers=h2)).json() == {"devices": 1}
    # Only the owner can remove it.
    await client.post("/api/push/unsubscribe", json={"endpoint": b.endpoint}, headers=h)
    assert (await client.get("/api/push/subscriptions", headers=h2)).json() == {"devices": 1}
    r = await client.post("/api/push/unsubscribe", json={"endpoint": b.endpoint}, headers=h2)
    assert r.status_code == 204
    assert (await client.get("/api/push/subscriptions", headers=h2)).json() == {"devices": 0}


async def test_test_alert_is_delivered_encrypted(app, client, vapid, monkeypatch):
    h = await new_user(client)
    assert (await client.post("/api/push/test", headers=h)).status_code == 404  # no device yet
    b = Browser()
    await client.post("/api/push/subscriptions", json=b.json(), headers=h)
    fake, got = fake_push_service({b.endpoint: b})
    alerts = app.state.alerts
    monkeypatch.setattr(
        alerts,
        "vapid",
        webpush.Vapid(vapid, get_settings().vapid_private_key, "mailto:ops@example.test"),
    )
    monkeypatch.setattr(alerts, "client", fake)
    r = await client.post("/api/push/test", headers=h)
    assert r.status_code == 200 and r.json() == {"sent": 1, "failed": 0, "removed": 0}
    assert got[0]["title"] == "Krikbuzz alerts are on"


async def test_wicket_fanout_respects_prefs_and_prunes(app, client, vapid):
    on, off, gone = Browser(), Browser(), Browser()
    for b, prefs in ((on, None), (off, {"wicketAlerts": False}), (gone, None)):
        h = await new_user(client)
        if prefs:
            await client.patch("/api/auth/me", json={"prefs": prefs}, headers=h)
        assert (
            await client.post("/api/push/subscriptions", json=b.json(), headers=h)
        ).status_code == 201
    fake, got = fake_push_service(
        {x.endpoint: x for x in (on, off, gone)}, status=lambda b: 410 if b is gone else 201
    )
    s = get_settings()
    alerts = PushAlerts(app.state.sessionmaker, s)
    alerts.client = fake
    msg = {
        "type": "ball", "seq": 77, "matchId": "demo", "game": 1, "battingTeam": "THR",
        "score": {"runs": 50, "wickets": 3, "overs": "7.2"}, "event": "WICKET",
        "wicket": {"kind": "caught", "playerOut": {"name": "Yash Mehra"}},
        "batter": {"name": "Yash Mehra"}, "bowler": {"name": "Omkar Nair"},
    }  # fmt: skip
    await alerts.on_ball(msg)
    for t in list(alerts.tasks):
        await t
    assert {g["_url"] for g in got} == {on.endpoint, gone.endpoint}  # opted-out fan skipped
    assert all(
        g["title"] == "WICKET! THR 50/3 (7.2 ov)" and g["tag"] == "kb-wicket-77" for g in got
    )
    async with app.state.sessionmaker() as db:
        left = set(
            await db.scalars(
                select(PushSubscription.endpoint).where(
                    PushSubscription.endpoint.in_([on.endpoint, off.endpoint, gone.endpoint])
                )
            )
        )
        assert left == {on.endpoint, off.endpoint}  # 410 Gone removed; opted-out kept, not sent
        n = await db.scalar(select(func.count()).select_from(PushSubscription))
        assert n >= 2
    await alerts.close()
