"""Password hashing (Argon2id) and JWT access tokens."""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from starlette.concurrency import run_in_threadpool

# OWASP-recommended Argon2id parameters (19 MiB, 2 passes, 1 lane): strong, yet
# light enough for small containers under concurrent logins.
_hasher = PasswordHasher(time_cost=2, memory_cost=19 * 1024, parallelism=1)

# Verified against when the email does not exist, so unknown and known emails
# take the same time (prevents user enumeration by timing).
_DUMMY_HASH = _hasher.hash("timing-equaliser-not-a-real-password")

JWT_ALG = "HS256"
JWT_ISSUER = "krikbuzz-live"


async def hash_password(password: str) -> str:
    # Hashing is CPU-bound: run it off the event loop so live feeds never stall.
    return await run_in_threadpool(_hasher.hash, password)


def _verify(stored_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored_hash or _DUMMY_HASH, password) and stored_hash is not None
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(stored_hash: str | None, password: str) -> bool:
    return await run_in_threadpool(_verify, stored_hash, password)


def needs_rehash(stored_hash: str) -> bool:
    return _hasher.check_needs_rehash(stored_hash)


def create_access_token(
    user_id: uuid.UUID, role: str, secret: str, ttl_minutes: int, version: int = 0
) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
        "ver": version,  # session generation: bumped on password change/reset to revoke tokens
    }
    return jwt.encode(payload, secret, algorithm=JWT_ALG)


def decode_access_token(token: str, secret: str) -> dict:
    """Raises jwt.PyJWTError on any problem (bad signature, expired, wrong alg, missing claims)."""
    return jwt.decode(
        token,
        secret,
        algorithms=[JWT_ALG],  # pinned: rejects "none" and algorithm-confusion tokens
        issuer=JWT_ISSUER,
        options={"require": ["sub", "exp", "iat", "iss"]},
    )
