"""Auth contract, security and persistence tests against a real PostgreSQL."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.config import get_settings
from app.models import User
from app.security import create_access_token
from app.seed import ensure_admin

pytestmark = pytest.mark.anyio
PW = "fan-password-123"
# Phase 7 added profile fields; the original five are unchanged.
USER_KEYS = {"id", "email", "name", "role", "createdAt", "favoriteTeam", "avatar", "prefs"}


async def signup(client, email, password=PW, name="Test Fan", **extra):
    return await client.post(
        "/api/auth/signup", json={"email": email, "password": password, "name": name, **extra}
    )


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- contract ----------


async def test_signup_contract(client, unique_email):
    r = await signup(client, unique_email)
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"token", "user"}
    assert isinstance(body["token"], str) and body["token"].count(".") == 2
    assert set(body["user"]) == USER_KEYS
    assert body["user"]["email"] == unique_email and body["user"]["role"] == "fan"


async def test_login_contract(client, unique_email):
    await signup(client, unique_email)
    r = await client.post("/api/auth/login", json={"email": unique_email, "password": PW})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"token", "user"} and set(body["user"]) == USER_KEYS


async def test_bearer_token_authenticates(client, unique_email):
    token = (await signup(client, unique_email)).json()["token"]
    r = await client.get("/api/auth/me", headers=bearer(token))
    assert r.status_code == 200 and r.json()["user"]["email"] == unique_email


# ---------- validation ----------


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "not-an-email", "password": PW, "name": "x"},
        {"email": "a@b.co", "password": "short", "name": "x"},
        {"email": "a@b.co", "password": "p" * 129, "name": "x"},
        {"email": "a@b.co", "password": PW, "name": "   "},
        {"password": PW, "name": "x"},
        {"email": "a@b.co", "name": "x"},
    ],
)
async def test_signup_validation_422(client, payload):
    assert (await client.post("/api/auth/signup", json=payload)).status_code == 422


async def test_email_is_case_insensitive(client, unique_email):
    assert (await signup(client, unique_email.upper())).json()["user"]["email"] == unique_email
    r = await client.post("/api/auth/login", json={"email": unique_email.upper(), "password": PW})
    assert r.status_code == 200
    assert (await signup(client, unique_email)).status_code == 409


async def test_name_defaults_from_email(client, unique_email):
    r = await client.post("/api/auth/signup", json={"email": unique_email, "password": PW})
    assert r.status_code == 201 and r.json()["user"]["name"] == unique_email.split("@")[0]


# ---------- security ----------


async def test_signup_cannot_self_assign_admin(client, unique_email):
    r = await signup(client, unique_email, role="admin")
    assert r.status_code == 201 and r.json()["user"]["role"] == "fan"


async def test_login_wrong_password_and_unknown_email_identical(client, unique_email):
    await signup(client, unique_email)
    a = await client.post("/api/auth/login", json={"email": unique_email, "password": "nope-nope"})
    b = await client.post("/api/auth/login", json={"email": "ghost@x.test", "password": PW})
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json() == {"detail": "Invalid email or password"}


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer garbage"}, {"Authorization": "Basic abc"}, bearer("a.b.c")],
)
async def test_bad_tokens_401(client, headers):
    r = await client.get("/api/auth/me", headers=headers)
    assert r.status_code == 401 and r.headers.get("www-authenticate") == "Bearer"


async def test_expired_and_foreign_tokens_401(client, unique_email):
    user_id = uuid.UUID((await signup(client, unique_email)).json()["user"]["id"])
    expired = create_access_token(user_id, "fan", get_settings().jwt_secret, -1)
    forged = create_access_token(user_id, "admin", "attacker-secret-" * 3, 60)
    for t in (expired, forged):
        assert (await client.get("/api/auth/me", headers=bearer(t))).status_code == 401


async def test_token_for_deleted_user_401(client, app, unique_email):
    token = (await signup(client, unique_email)).json()["token"]
    async with app.state.sessionmaker() as db:
        await db.execute(text("DELETE FROM users WHERE email = :e"), {"e": unique_email})
        await db.commit()
    assert (await client.get("/api/auth/me", headers=bearer(token))).status_code == 401


# ---------- roles ----------


async def test_fan_forbidden_admin_allowed(client):
    fan = (await signup(client, f"f_{uuid.uuid4().hex[:8]}@x.test")).json()["token"]
    assert (await client.get("/api/_test/admin", headers=bearer(fan))).status_code == 403
    admin = await client.post(
        "/api/auth/login",
        json={"email": "admin@krikbuzz.test", "password": "admin-test-password-123"},
    )
    assert admin.status_code == 200 and admin.json()["user"]["role"] == "admin"
    r = await client.get("/api/_test/admin", headers=bearer(admin.json()["token"]))
    assert r.status_code == 200


async def test_role_comes_from_database_not_token(client, app, unique_email):
    """A token minted while admin stops working the moment the DB role is demoted."""
    body = (await signup(client, unique_email)).json()
    async with app.state.sessionmaker() as db:
        await db.execute(text("UPDATE users SET role='admin' WHERE email=:e"), {"e": unique_email})
        await db.commit()
    token = body["token"]
    assert (await client.get("/api/_test/admin", headers=bearer(token))).status_code == 200
    async with app.state.sessionmaker() as db:
        await db.execute(text("UPDATE users SET role='fan' WHERE email=:e"), {"e": unique_email})
        await db.commit()
    assert (await client.get("/api/_test/admin", headers=bearer(token))).status_code == 403


async def test_admin_seed_idempotent_and_self_healing(app):
    s = get_settings()
    async with app.state.sessionmaker() as db:
        await db.execute(text("UPDATE users SET role='fan' WHERE email=:e"), {"e": s.admin_email})
        await db.commit()
    await asyncio.gather(
        ensure_admin(app.state.sessionmaker, s), ensure_admin(app.state.sessionmaker, s)
    )
    async with app.state.sessionmaker() as db:
        rows = (await db.execute(select(User).where(User.email == s.admin_email))).scalars().all()
    assert len(rows) == 1 and rows[0].role == "admin"


# ---------- concurrency & persistence ----------


async def test_concurrent_duplicate_signups_exactly_one_wins(client, unique_email):
    results = await asyncio.gather(*(signup(client, unique_email) for _ in range(5)))
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409, 409, 409, 409]


async def test_password_persisted_as_argon2id(app, client, unique_email):
    await signup(client, unique_email)
    async with app.state.sessionmaker() as db:
        stored = await db.scalar(select(User.password_hash).where(User.email == unique_email))
        count = await db.scalar(select(func.count()).where(User.email == unique_email))
    assert stored.startswith("$argon2id$") and PW not in stored and count == 1


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO users(email,name,password_hash,role) VALUES ('r@x.test','n','$argon2id$x','superuser')",
        "INSERT INTO users(email,name,password_hash) VALUES ('UPPER@x.test','n','$argon2id$x')",
        "INSERT INTO users(email,name,password_hash) VALUES ('p@x.test','n','plaintext')",
        "INSERT INTO users(email,name,password_hash) VALUES ('b@x.test','  ','$argon2id$x')",
    ],
)
async def test_database_constraints_reject_bad_rows(app, sql):
    async with app.state.sessionmaker() as db:
        with pytest.raises(IntegrityError):
            await db.execute(text(sql))
        await db.rollback()
