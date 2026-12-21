"""Unit tests for hashing and tokens (no database needed)."""

import base64
import json
import uuid

import jwt
import pytest

from app.security import create_access_token, decode_access_token, hash_password, verify_password

pytestmark = pytest.mark.anyio
SECRET = "s" * 48


async def test_argon2id_hash_and_verify():
    h = await hash_password("correct horse battery")
    assert h.startswith("$argon2id$")
    assert "correct horse" not in h
    assert await verify_password(h, "correct horse battery")
    assert not await verify_password(h, "wrong password")


async def test_verify_unknown_user_is_false_not_error():
    assert not await verify_password(None, "anything")
    assert not await verify_password("not-a-hash", "anything")


async def test_same_password_gets_different_salts():
    assert await hash_password("same-password") != await hash_password("same-password")


def test_token_roundtrip():
    uid = uuid.uuid4()
    claims = decode_access_token(create_access_token(uid, "fan", SECRET, 5), SECRET)
    assert claims["sub"] == str(uid) and claims["role"] == "fan"


def test_expired_token_rejected():
    token = create_access_token(uuid.uuid4(), "fan", SECRET, -1)
    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token, SECRET)


def test_wrong_secret_rejected():
    token = create_access_token(uuid.uuid4(), "admin", "x" * 48, 5)
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token, SECRET)


def test_alg_none_rejected():
    def b64(d: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()

    forged = f"{b64({'alg': 'none', 'typ': 'JWT'})}.{b64({'sub': str(uuid.uuid4()), 'role': 'admin', 'iss': 'krikbuzz-live', 'iat': 1, 'exp': 9999999999})}."
    with pytest.raises(jwt.PyJWTError):
        decode_access_token(forged, SECRET)
