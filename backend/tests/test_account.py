"""Profile edits, password change/reset (session revocation), stats, and real WebAuthn
ceremonies driven by a software authenticator (P-256 key, 'none' attestation)."""

import base64
import hashlib
import json
import os
import uuid

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import update

from app.config import get_settings
from app.models import PasswordReset

pytestmark = pytest.mark.anyio
PW = "account-password-123"
ORIGIN = "http://localhost:5173"


async def new_user(client, name="Acct Fan"):
    email = f"acct_{uuid.uuid4().hex[:10]}@example.test"
    r = await client.post("/api/auth/signup", json={"email": email, "password": PW, "name": name})
    assert r.status_code == 201
    return email, {"Authorization": f"Bearer {r.json()['token']}"}


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class SoftAuthenticator:
    def __init__(self, rp_id="localhost"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred = os.urandom(16)
        self.count = 0
        self.rp_hash = hashlib.sha256(rp_id.encode()).digest()

    def _cose(self):
        n = self.key.public_key().public_numbers()
        return cbor2.dumps(
            {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}
        )

    def create(self, options, origin=ORIGIN):
        cd = json.dumps(
            {"type": "webauthn.create", "challenge": options["challenge"], "origin": origin}
        ).encode()
        auth = (
            self.rp_hash + bytes([0x45]) + self.count.to_bytes(4, "big") + bytes(16)
            + len(self.cred).to_bytes(2, "big") + self.cred + self._cose()
        )  # fmt: skip
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {
            "id": b64u(self.cred), "rawId": b64u(self.cred), "type": "public-key",
            "response": {"clientDataJSON": b64u(cd), "attestationObject": b64u(att), "transports": ["internal"]},
            "clientExtensionResults": {},
        }  # fmt: skip

    def get(self, options, user_handle, origin=ORIGIN):
        self.count += 1
        cd = json.dumps(
            {"type": "webauthn.get", "challenge": options["challenge"], "origin": origin}
        ).encode()
        auth = self.rp_hash + bytes([0x05]) + self.count.to_bytes(4, "big")
        sig = self.key.sign(auth + hashlib.sha256(cd).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": b64u(self.cred), "rawId": b64u(self.cred), "type": "public-key",
            "response": {"clientDataJSON": b64u(cd), "authenticatorData": b64u(auth), "signature": b64u(sig), "userHandle": user_handle},
            "clientExtensionResults": {},
        }  # fmt: skip


# ---------------------------------------------------------------- profile
async def test_profile_update_and_validation(client):
    _, h = await new_user(client)
    avatar = "data:image/webp;base64," + b64u(b"x" * 30).replace("-", "+").replace("_", "/") + "=="
    r = await client.patch(
        "/api/auth/me",
        headers=h,
        json={
            "name": "  Riya   K ",
            "favoriteTeam": "THR",
            "avatar": avatar,
            "prefs": {"celebrations": False},
        },
    )
    assert r.status_code == 200
    u = r.json()["user"]
    assert u["name"] == "Riya K" and u["favoriteTeam"] == "THR" and u["avatar"] == avatar
    assert u["prefs"] == {"celebrations": False}
    me = (await client.get("/api/auth/me", headers=h)).json()["user"]
    assert me["favoriteTeam"] == "THR"
    for bad in (
        {"favoriteTeam": "IND"},
        {"avatar": "javascript:alert(1)"},
        {"prefs": {"x": True}},
        {"name": "   "},
    ):
        assert (await client.patch("/api/auth/me", headers=h, json=bad)).status_code == 422
    r = await client.patch("/api/auth/me", headers=h, json={"favoriteTeam": "", "avatar": None})
    assert r.json()["user"]["favoriteTeam"] is None and r.json()["user"]["avatar"] is None
    assert (await client.patch("/api/auth/me", json={"name": "x"})).status_code == 401


async def test_change_password_revokes_old_sessions(client):
    email, h = await new_user(client)
    r = await client.post(
        "/api/auth/password",
        headers=h,
        json={"currentPassword": "wrong-pass", "newPassword": "new-password-456"},
    )
    assert r.status_code == 400
    r = await client.post(
        "/api/auth/password",
        headers=h,
        json={"currentPassword": PW, "newPassword": "new-password-456"},
    )
    assert r.status_code == 200
    fresh = {"Authorization": f"Bearer {r.json()['token']}"}
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401  # old session revoked
    assert (await client.get("/api/auth/me", headers=fresh)).status_code == 200
    assert (
        await client.post("/api/auth/login", json={"email": email, "password": PW})
    ).status_code == 401
    assert (
        await client.post("/api/auth/login", json={"email": email, "password": "new-password-456"})
    ).status_code == 200


# ---------------------------------------------------------------- forgot / reset
async def test_forgot_is_honest_when_email_not_configured(client, monkeypatch):
    s = get_settings()  # independent of a developer's own SMTP settings in .env
    monkeypatch.setattr(s, "smtp_host", "")
    monkeypatch.setattr(s, "mail_from", "")
    r = await client.post("/api/auth/forgot", json={"email": "nobody@example.test"})
    assert r.status_code == 503 and "not configured" in r.json()["detail"]


async def test_forgot_and_reset_flow(app, client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(s, "mail_from", "Krikbuzz <no-reply@example.test>")
    sent = []

    async def fake_send(_s, to, subject, text, html):
        sent.append((to, text))

    monkeypatch.setattr("app.services.mailer.send", fake_send)
    email, h = await new_user(client)
    r = await client.post("/api/auth/forgot", json={"email": "unknown@example.test"})
    assert r.status_code == 202 and not sent  # same answer, no email: no enumeration
    r1 = await client.post("/api/auth/forgot", json={"email": email.upper()})
    assert r1.status_code == 202 and r1.json() == r.json()
    assert len(sent) == 1 and sent[0][0] == email
    token = sent[0][1].split("/reset?token=")[1].split()[0]
    await client.post("/api/auth/forgot", json={"email": email})  # a newer link retires the first
    newest = sent[-1][1].split("/reset?token=")[1].split()[0]
    assert (
        await client.post(
            "/api/auth/reset", json={"token": token, "password": "reset-password-789"}
        )
    ).status_code == 400
    r = await client.post(
        "/api/auth/reset", json={"token": newest, "password": "reset-password-789"}
    )
    assert r.status_code == 200 and r.json()["user"]["email"] == email
    assert (await client.get("/api/auth/me", headers=h)).status_code == 401  # sessions revoked
    assert (
        await client.post("/api/auth/reset", json={"token": newest, "password": "another-pass-000"})
    ).status_code == 400  # single use
    assert (
        await client.post(
            "/api/auth/login", json={"email": email, "password": "reset-password-789"}
        )
    ).status_code == 200
    assert (await client.post("/api/auth/forgot", json={"email": email})).status_code == 202  # 3rd
    r = await client.post("/api/auth/forgot", json={"email": email})
    assert r.status_code == 429  # 4th within 15 minutes


async def test_expired_reset_link_rejected(app, client, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(s, "mail_from", "no-reply@example.test")
    sent = []

    async def fake_send(_s, to, subject, text, html):
        sent.append(text)

    monkeypatch.setattr("app.services.mailer.send", fake_send)
    email, _ = await new_user(client)
    await client.post("/api/auth/forgot", json={"email": email})
    token = sent[0].split("/reset?token=")[1].split()[0]
    async with app.state.sessionmaker() as db:
        await db.execute(
            update(PasswordReset)
            .where(PasswordReset.token_hash == hashlib.sha256(token.encode()).digest())
            .values(expires_at=PasswordReset.created_at)
        )
        await db.commit()
    assert (
        await client.post(
            "/api/auth/reset", json={"token": token, "password": "reset-password-789"}
        )
    ).status_code == 400


# ---------------------------------------------------------------- stats
async def test_stats_from_real_data(client):
    _, h = await new_user(client)
    r = await client.get("/api/auth/me/stats", headers=h)
    assert r.status_code == 200
    d = r.json()
    assert (
        d["predictions"] == 0 and d["accuracy"] is None and d["points"] == 0 and d["rank"] is None
    )
    assert len(d["achievements"]) == 8 and not any(a["earned"] for a in d["achievements"])
    await client.post("/api/matches/demo/chat", headers=h, json={"text": "hello stands"})
    assert (await client.get("/api/auth/me/stats", headers=h)).json()["chatMessages"] == 1
    assert (await client.get("/api/auth/me/stats")).status_code == 401


# ---------------------------------------------------------------- passkeys
async def test_passkey_register_login_and_remove(client):
    email, h = await new_user(client, "Passkey Fan")
    dev = SoftAuthenticator()
    r = await client.post("/api/auth/passkeys/register/options", headers=h)
    assert r.status_code == 200
    reg = r.json()
    assert reg["options"]["rp"]["id"] == "localhost"
    assert reg["options"]["authenticatorSelection"]["residentKey"] == "required"
    user_handle = reg["options"]["user"]["id"]
    r = await client.post(
        "/api/auth/passkeys/register/verify",
        headers=h,
        json={
            "challengeId": reg["challengeId"],
            "credential": dev.create(reg["options"]),
            "name": "Laptop",
        },
    )
    assert r.status_code == 201 and r.json()["passkey"]["name"] == "Laptop"
    pid = r.json()["passkey"]["id"]
    # the same challenge cannot be reused
    r = await client.post(
        "/api/auth/passkeys/register/verify",
        headers=h,
        json={"challengeId": reg["challengeId"], "credential": dev.create(reg["options"])},
    )
    assert r.status_code == 400

    # usernameless login
    opt = (await client.post("/api/auth/passkeys/login/options")).json()
    r = await client.post(
        "/api/auth/passkeys/login/verify",
        json={
            "challengeId": opt["challengeId"],
            "credential": dev.get(opt["options"], user_handle),
        },
    )
    assert r.status_code == 200 and r.json()["user"]["email"] == email
    assert (
        await client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    ).status_code == 200
    # replayed challenge, wrong origin and a forged signature are all rejected
    r = await client.post(
        "/api/auth/passkeys/login/verify",
        json={
            "challengeId": opt["challengeId"],
            "credential": dev.get(opt["options"], user_handle),
        },
    )
    assert r.status_code == 400
    opt = (await client.post("/api/auth/passkeys/login/options")).json()
    bad = dev.get(opt["options"], user_handle, origin="https://evil.example")
    assert (
        await client.post(
            "/api/auth/passkeys/login/verify",
            json={"challengeId": opt["challengeId"], "credential": bad},
        )
    ).status_code == 400
    opt = (await client.post("/api/auth/passkeys/login/options")).json()
    forged = dev.get(opt["options"], user_handle)
    forged["response"]["signature"] = b64u(
        SoftAuthenticator().key.sign(b"x", ec.ECDSA(hashes.SHA256()))
    )
    assert (
        await client.post(
            "/api/auth/passkeys/login/verify",
            json={"challengeId": opt["challengeId"], "credential": forged},
        )
    ).status_code == 400

    lst = (await client.get("/api/auth/passkeys", headers=h)).json()["passkeys"]
    assert [p["id"] for p in lst] == [pid] and lst[0]["lastUsedAt"]
    _, other = await new_user(client)
    assert (await client.delete(f"/api/auth/passkeys/{pid}", headers=other)).status_code == 404
    assert (await client.delete(f"/api/auth/passkeys/{pid}", headers=h)).status_code == 204
    opt = (await client.post("/api/auth/passkeys/login/options")).json()
    r = await client.post(
        "/api/auth/passkeys/login/verify",
        json={
            "challengeId": opt["challengeId"],
            "credential": dev.get(opt["options"], user_handle),
        },
    )
    assert r.status_code == 400  # removed passkeys no longer sign in
